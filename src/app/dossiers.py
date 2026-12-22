"""Dossiers clients sur disque : création, dépôt et liste des documents (US-01).

Rangement : `<racine>/<id>/dossier.json` (client, date) et `<racine>/<id>/documents/<fichier>`.
shortcut: dossiers et documents lus sur le disque ; passer à la base SQLite unique quand EN-10 aura fixé son schéma.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

MAX_BYTES = 20 * 1024 * 1024
MAX_CLIENT_LENGTH = 200
# Sous la limite d'un chemin complet sous Windows (260 caractères) et d'un nom sous Linux (255 octets).
MAX_NAME_LENGTH = 120
# shortcut: un DOCX n'est contrôlé que comme une archive ZIP ; la lecture du document (US-02) refusera un faux DOCX.
SIGNATURES = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}
_ID = re.compile(r"^[0-9a-f]{32}$")
# Interdits par Windows ; « : » y écrirait le contenu dans un flux caché, absent de la liste.
_FORBIDDEN_IN_NAME = re.compile(r'[<>:"|?*\x00-\x1f]')


def create_dossier(root: Path, client: str) -> str:
    client = client.strip()
    if not client:
        raise ValueError("Le nom du client est obligatoire.")
    if len(client) > MAX_CLIENT_LENGTH:
        raise ValueError(f"Le nom du client dépasse {MAX_CLIENT_LENGTH} caractères.")
    dossier_id = uuid.uuid4().hex
    folder = root / dossier_id
    (folder / "documents").mkdir(parents=True)
    meta = {"client": client, "cree_le": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (folder / "dossier.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return dossier_id


def get_dossier(root: Path, dossier_id: str) -> dict | None:
    """Métadonnées du dossier, ou None si l'identifiant est invalide ou inconnu."""
    if not _ID.match(dossier_id):
        return None
    meta = root / dossier_id / "dossier.json"
    if not meta.is_file():
        return None
    return json.loads(meta.read_text(encoding="utf-8"))


def list_documents(root: Path, dossier_id: str) -> list[str]:
    return sorted(p.name for p in (root / dossier_id / "documents").iterdir() if p.is_file())


def save_document(root: Path, dossier_id: str, filename: str, data: bytes) -> str | None:
    """Enregistre un document du dossier (déjà vérifié par get_dossier).

    Renvoie None si le fichier est accepté, sinon le message de refus, qui nomme le fichier.
    """
    # Le navigateur peut envoyer un chemin complet (Windows ou Unix) : on ne garde que le nom.
    name = PureWindowsPath(filename or "").name.strip()
    if not name or name.startswith("."):
        return f"« {filename} » : nom de fichier invalide."
    if len(name) > MAX_NAME_LENGTH or _FORBIDDEN_IN_NAME.search(name):
        return (
            f"{name} : nom de fichier invalide ({MAX_NAME_LENGTH} caractères maximum, "
            'sans < > : " | ? *). Renommez le fichier puis déposez-le à nouveau.'
        )
    suffix = Path(name).suffix.lower()
    if suffix not in SIGNATURES:
        return f"{name} : format non pris en charge (PDF ou DOCX uniquement)."
    if not data:
        return f"{name} : fichier vide."
    if len(data) > MAX_BYTES:
        return f"{name} : fichier trop volumineux ({MAX_BYTES // (1024 * 1024)} Mo maximum)."
    if not data.startswith(SIGNATURES[suffix]):
        return f"{name} : le contenu n'est pas celui d'un fichier {suffix[1:].upper()}."
    try:
        # "xb" : création exclusive, un document déjà déposé n'est jamais écrasé.
        with open(root / dossier_id / "documents" / name, "xb") as out:
            out.write(data)
    except FileExistsError:
        return f"{name} : un document porte déjà ce nom dans ce dossier."
    return None
