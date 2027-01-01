"""Entraîne le vérificateur sur SciFact, puis l'exporte en ONNX int8 (US-14), sur une machine avec GPU.

    python -m src.verification.train --out models/alerte

`--epochs 0` exporte le modèle de départ : la comparaison avec et sans fine-tuning passe par le même export.
"""

from __future__ import annotations

import argparse
import os
import random
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from src.training.finetune import export

from .alerte import LABELS, MAX_TOKENS
from .pairs import Pair, download, scifact

BASE_MODEL = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"
REVISION = "b5113eb38ab63efdd7f280f8c144ea8b13f978ce"
ARCHIVE = Path("data/raw/scifact/data.tar.gz")
MICRO_BATCH = 2


def train(model, tokenizer, pairs: list[Pair], args: argparse.Namespace) -> None:
    model.cuda().train()
    # Les plongements (plus de la moitié des poids) restent figés : tient dans 8 Go et garde le multilingue.
    model.base_model.embeddings.requires_grad_(False)
    parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
    optimizer = torch.optim.AdamW(parameters, lr=args.lr)

    def length(pair: Pair) -> int:
        return len(tokenizer(pair.passage, pair.sentence, verbose=False)["input_ids"])

    # Comme dans l'application, un passage trop long n'est pas coupé : la paire est laissée de côté.
    pairs = [pair for pair in pairs if length(pair) <= MAX_TOKENS]
    print(f"{len(pairs)} paires d'entraînement", flush=True)
    total = args.epochs * (len(pairs) // args.batch)
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda step: min((step + 1) / max(1, total // 10), (total - step) / total)
    )
    for epoch in range(args.epochs):
        random.shuffle(pairs)
        losses = []
        for start in range(0, len(pairs) - args.batch + 1, args.batch):
            # Un lot est calculé par morceaux de textes de même longueur : un lot entier ne tient pas dans 8 Go.
            batch = sorted(pairs[start : start + args.batch], key=length)
            for part in (batch[index : index + MICRO_BATCH] for index in range(0, args.batch, MICRO_BATCH)):
                inputs = tokenizer(
                    [pair.passage for pair in part],
                    [pair.sentence for pair in part],
                    padding=True,
                    return_tensors="pt",
                ).to("cuda")
                labels = torch.tensor([LABELS.index(pair.label) for pair in part]).cuda()
                # bfloat16 et non float16 : mDeBERTa dépasse les limites du float16.
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    logits = model(input_ids=inputs["input_ids"], attention_mask=inputs["attention_mask"]).logits
                loss = torch.nn.functional.cross_entropy(logits.float(), labels, reduction="sum") / args.batch
                loss.backward()
                losses.append(loss.item())
            torch.nn.utils.clip_grad_norm_(parameters, 1.0)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad()
        steps = len(pairs) // args.batch
        print(f"époque {epoch + 1}/{args.epochs}, perte {sum(losses) / steps:.3f}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=ARCHIVE, help="SciFact, téléchargé s'il manque")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--lr", type=float, default=1e-5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    # Pas de noyau de calcul compilé téléchargé par transformers : le même calcul sur chaque machine.
    os.environ["USE_HUB_KERNELS"] = "NO"
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=REVISION)
    model = AutoModelForSequenceClassification.from_pretrained(BASE_MODEL, revision=REVISION, dtype=torch.float32)
    names = [model.config.id2label[index] for index in range(model.config.num_labels)]
    if names != ["entailment", "neutral", "contradiction"]:
        raise ValueError(f"ordre des sorties inattendu : {names}")
    if args.epochs:
        train(model, tokenizer, scifact(download(args.archive))["train"], args)
    export(model, tokenizer, args.out)


if __name__ == "__main__":
    main()
