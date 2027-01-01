"""Fine-tuning de bge-reranker-v2-m3 puis export ONNX int8 (US-10), sur une machine avec GPU.

    python -m src.training.finetune --train data/processed/reranker/train.jsonl --out models/reranker

`--epochs 0` exporte le modèle de départ : la comparaison avec et sans fine-tuning passe par le même export.
"""

from __future__ import annotations

import argparse
import json
import random
import tempfile
from pathlib import Path

import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModelForSequenceClassification, AutoTokenizer

BASE_MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"


def train(model, tokenizer, examples: list[dict], args: argparse.Namespace) -> None:
    model.cuda().train()
    model.gradient_checkpointing_enable()
    # Les plongements (près de la moitié des poids) restent figés : tient dans 8 Go et garde le multilingue.
    model.base_model.embeddings.requires_grad_(False)
    parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
    optimizer = torch.optim.AdamW(parameters, lr=args.lr)
    total = args.max_steps or args.epochs * (len(examples) // args.accumulate)
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda step: min((step + 1) / max(1, total // 10), (total - step) / total)
    )
    scaler = torch.amp.GradScaler()
    step = 0
    while step < total:
        random.shuffle(examples)
        for start in range(0, len(examples) - args.accumulate + 1, args.accumulate):
            loss_sum = 0.0
            for example in examples[start : start + args.accumulate]:
                texts = [example["positive"], *example["negatives"]]
                inputs = tokenizer(
                    [example["query"]] * len(texts),
                    texts,
                    padding=True,
                    truncation="only_second",
                    max_length=512,
                    return_tensors="pt",
                ).to("cuda")
                with torch.autocast("cuda", dtype=torch.float16):
                    logits = model(**inputs).logits.view(1, -1)
                # Le texte pertinent (position 0) doit passer devant ses négatifs difficiles.
                loss = torch.nn.functional.cross_entropy(logits.float(), torch.zeros(1, dtype=torch.long).cuda())
                scaler.scale(loss / args.accumulate).backward()
                loss_sum += loss.item()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(parameters, 1.0)
            scaler.step(optimizer)
            scaler.update()
            schedule.step()
            optimizer.zero_grad()
            step += 1
            if step % 20 == 0 or step == total:
                print(f"pas {step}/{total}, perte {loss_sum / args.accumulate:.3f}", flush=True)
            if step == total:
                break


class _Logits(torch.nn.Module):
    def __init__(self, model) -> None:
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask):
        return self.model(input_ids=input_ids, attention_mask=attention_mask).logits


def export(model, tokenizer, out: Path) -> None:
    """model.onnx (int8) et tokenizer.json, les deux fichiers lus par src/search/rerank.py."""
    out.mkdir(parents=True, exist_ok=True)
    inputs = tokenizer(["requête"], ["texte"], return_tensors="pt")
    axes = {0: "batch", 1: "sequence"}
    with tempfile.TemporaryDirectory() as directory:
        full = Path(directory) / "model.onnx"
        torch.onnx.export(
            _Logits(model.cpu().float().eval()),
            (inputs["input_ids"], inputs["attention_mask"]),
            str(full),
            input_names=["input_ids", "attention_mask"],
            output_names=["logits"],
            dynamic_axes={"input_ids": axes, "attention_mask": axes, "logits": {0: "batch"}},
            opset_version=17,
            dynamo=False,
        )
        quantize_dynamic(full, out / "model.onnx", weight_type=QuantType.QInt8)
    tokenizer.backend_tokenizer.save(str(out / "tokenizer.json"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--train", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--max-steps", type=int, default=0, help="arrêt anticipé, pour un essai")
    parser.add_argument("--accumulate", type=int, default=8, help="exemples par pas")
    parser.add_argument("--lr", type=float, default=1e-5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if (args.epochs or args.max_steps) and not args.train:
        parser.error("--train est nécessaire, sauf avec --epochs 0")
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=REVISION)
    model = AutoModelForSequenceClassification.from_pretrained(BASE_MODEL, revision=REVISION, dtype=torch.float32)
    if args.epochs or args.max_steps:
        lines = args.train.read_text(encoding="utf-8").splitlines()
        train(model, tokenizer, [json.loads(line) for line in lines], args)
    export(model, tokenizer, args.out)


if __name__ == "__main__":
    main()
