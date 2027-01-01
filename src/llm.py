"""LLM facultatif, derrière une API au format d'OpenAI : Groq pour les essais, un serveur local ensuite (US-21).

Choisi par LLM_BASE_URL, LLM_MODEL et LLM_API_KEY (inutile en local). Sans les deux premiers, l'application s'en passe.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from http.client import HTTPException
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from src.search.providers import SearchError, _http_post

# Un modèle local peut mettre plus d'une minute à répondre.
TIMEOUT = 300
_FAILURES = {
    401: "la clé LLM_API_KEY est refusée",
    404: "l'adresse LLM_BASE_URL ou le modèle LLM_MODEL n'existe pas",
    413: "le texte envoyé est trop long pour ce service",
    429: "la limite d'utilisation du service est atteinte, réessayez plus tard",
}

Reply = TypeVar("Reply", bound=BaseModel)


class LLMError(RuntimeError):
    """Pas de réponse utilisable ; le message est affiché au consultant."""


def configured() -> bool:
    return bool(os.getenv("LLM_BASE_URL") and os.getenv("LLM_MODEL"))


def complete(system: str, user: str, schema: type[Reply], cache_dir: Path) -> Reply:
    """Réponse du modèle, contrôlée par `schema`. La même demande n'est envoyée qu'une fois."""
    if not configured():
        raise LLMError("aucun modèle n'est configuré : voir LLM_BASE_URL et LLM_MODEL dans .env.example.")
    url = os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions"
    body = {
        "model": os.environ["LLM_MODEL"],
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    key = hashlib.sha256(json.dumps([url, body], sort_keys=True).encode("utf-8")).hexdigest()
    cache = cache_dir / f"{key}.json"
    if cache.is_file():
        try:
            return schema.model_validate_json(cache.read_bytes())
        except ValidationError as error:
            raise LLMError(f"réponse enregistrée illisible : supprimez {cache}.") from error

    # Groq refuse (403) le User-Agent par défaut de Python.
    headers = {"Content-Type": "application/json", "User-Agent": "llm-client/1.0"}
    if os.getenv("LLM_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['LLM_API_KEY']}"
    try:
        payload = json.loads(_http_post(url, headers, json.dumps(body).encode("utf-8"), TIMEOUT))
        reply = schema.model_validate_json(payload["choices"][0]["message"]["content"])
    except SearchError as error:
        raise LLMError(f"le modèle n'a pas répondu : {_FAILURES.get(error.status_code, error)}.") from error
    except (OSError, HTTPException) as error:  # connexion coupée pendant la réponse
        raise LLMError("la connexion au modèle a été coupée, réessayez.") from error
    except (ValueError, KeyError, IndexError, TypeError) as error:  # ValidationError est une ValueError
        raise LLMError("le modèle a renvoyé une réponse inutilisable, réessayez.") from error
    cache_dir.mkdir(parents=True, exist_ok=True)
    temporary = cache.with_suffix(f".{uuid.uuid4().hex}.tmp")
    temporary.write_text(reply.model_dump_json(), encoding="utf-8")
    temporary.replace(cache)
    return reply
