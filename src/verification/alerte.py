"""Vérifie qu'une phrase reformulée reste soutenue par son passage d'origine (US-14).

Un modèle NLI (il juge si un texte en implique un autre) donne une probabilité, pas une preuve : le
consultant relit toujours le passage. Choix du modèle et mesures : docs/alerte.md.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

LOGGER = logging.getLogger(__name__)
# Hors du dépôt (.gitignore) : model.onnx, tokenizer.json et seuil.json, voir docs/alerte.md.
MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "alerte"
THRESHOLD_FILE = "seuil.json"
MAX_TOKENS = 512
# Ordre des sorties du modèle.
LABELS = ("SUPPORT", "NOINFO", "CONTRADICT")

Status = Literal["identique", "non_faite", "alerte", "sans_alerte"]


class Verifier:
    """Modèle NLI au format ONNX, sur CPU."""

    def __init__(self, model_dir: Path) -> None:
        missing = [name for name in ("model.onnx", "tokenizer.json") if not (model_dir / name).is_file()]
        if missing:
            raise FileNotFoundError(f"vérificateur absent : {', '.join(missing)} introuvable dans {model_dir}")
        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tokenizer.no_padding()
        self._tokenizer.no_truncation()
        self._session = onnxruntime.InferenceSession(
            str(model_dir / "model.onnx"), providers=["CPUExecutionProvider"]
        )

    def support(self, passage: str, sentence: str) -> float:
        """Probabilité, entre 0 et 1, que le passage soutienne la phrase."""
        ids = np.array([self._tokenizer.encode(passage, sentence).ids], dtype=np.int64)
        # Couper le passage pourrait enlever ce qui soutient la phrase : mieux vaut ne pas répondre.
        if ids.shape[1] > MAX_TOKENS:
            raise ValueError(f"textes trop longs : {ids.shape[1]} tokens, maximum {MAX_TOKENS}")
        logits = self._session.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0][0]
        if len(logits) != len(LABELS) or not np.isfinite(logits).all():
            raise ValueError(f"réponse inattendue du vérificateur : {logits}")
        odds = np.exp(logits - logits.max())
        return float(odds[LABELS.index("SUPPORT")] / odds.sum())


def read_threshold(model_dir: Path) -> float:
    """Seuil fixé pour ce modèle par src/verification/measure.py."""
    threshold = json.loads((model_dir / THRESHOLD_FILE).read_text(encoding="utf-8"))["seuil"]
    if not 0 < threshold < 1:
        raise ValueError(f"seuil inattendu dans {model_dir / THRESHOLD_FILE} : {threshold}")
    return threshold


@lru_cache(maxsize=1)
def _load(model_dir: Path) -> tuple[Verifier, float]:
    return Verifier(model_dir), read_threshold(model_dir)


def check(passage: str, original: str, sentence: str) -> Status:
    """Compare `sentence`, reformulée à partir de `original`, au passage d'où vient `original`.

    Un simple morceau du passage n'est pas « identique » : couper une phrase peut en changer le sens.
    """
    if sentence.split() == original.split():
        return "identique"
    try:
        verifier, threshold = _load(MODEL_DIR)
        return "alerte" if verifier.support(passage, sentence) < threshold else "sans_alerte"
    except Exception as error:  # modèle absent, abîmé ou texte trop long : ne jamais conclure « aucune alerte »
        # Le type suffit : le message pourrait contenir le texte du client.
        LOGGER.warning("Vérification non faite (%s)", type(error).__name__)
        return "non_faite"
