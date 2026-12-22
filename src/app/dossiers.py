"""Dossiers clients sur disque : création, dépôt, contrôle et envoi des documents (US-01, US-02).

Rangement, sous `<racine>/<id>/` :
- `dossier.json` : client, date de création ;
- `documents/<fichier>` : les documents déposés, tous lisibles ;
- `pages_vides/<fichier>.json` : pages sans texte d'un document, et si le client les a confirmées ;
- `envoi.json` : date d'envoi ; sa présence ferme le dépôt.
shortcut: dossiers et documents lus sur le disque ; passer à la base SQLite unique quand EN-10 aura fixé son schéma.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

from src.ingestion import UnreadableDocumentError, ingest_file

MAX_BYTES = 20 * 1024 * 1024
MAX_CLIENT_LENGTH = 200
# Sous la limite d'un chemin complet sous Windows (260 caractères) et d'un nom sous Linux (255 octets).
MAX_NAME_LENGTH = 120
# Premier tri avant la lecture complète, qui refuse les documents illisibles.
SIGNATURES = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}
# Word enregistre un DOCX protégé par mot de passe dans l'ancien conteneur OLE, celui des .doc.
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0"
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
    dossier = json.loads(meta.read_text(encoding="utf-8"))
    sent = root / dossier_id / "envoi.json"
    dossier["envoye_le"] = (
        json.loads(sent.read_text(encoding="utf-8"))["envoye_le"] if sent.is_file() else None
    )
    return dossier


def _empty_pages_file(root: Path, dossier_id: str, name: str) -> Path:
    return root / dossier_id / "pages_vides" / f"{name}.json"


def _write_empty_pages(record: Path, pages: list[int], confirmed: bool) -> None:
    record.parent.mkdir(exist_ok=True)
    record.write_text(json.dumps({"pages": pages, "confirme": confirmed}), encoding="utf-8")


def _document(root: Path, dossier_id: str, name: str) -> dict:
    record = _empty_pages_file(root, dossier_id, name)
    empty = json.loads(record.read_text(encoding="utf-8")) if record.is_file() else {}
    return {
        "nom": name,
        "pages_vides": empty.get("pages", []),
        "confirme": empty.get("confirme", False),
    }


def list_documents(root: Path, dossier_id: str) -> list[dict]:
    """Documents déposés : `nom`, `pages_vides` (numéros) et `confirme` (le client accepte ces pages)."""
    names = sorted(p.name for p in (root / dossier_id / "documents").iterdir() if p.is_file())
    return [_document(root, dossier_id, name) for name in names]


def _check_document(root: Path, dossier_id: str, name: str) -> None:
    """Lit le document en entier et note ses pages vides ; lève UnreadableDocumentError s'il est illisible."""
    pages = ingest_file(root / dossier_id / "documents" / name, dossier_id).empty_pages
    # Une confirmation ne vaut que pour les pages que le client a vues.
    if pages != _document(root, dossier_id, name)["pages_vides"]:
        _write_empty_pages(_empty_pages_file(root, dossier_id, name), pages, confirmed=False)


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
    if suffix == ".docx" and data.startswith(OLE_SIGNATURE):
        return (
            f"{name} : document protégé par mot de passe ou ancien format .doc. "
            "Enregistrez-le en DOCX sans mot de passe."
        )
    if not data.startswith(SIGNATURES[suffix]):
        return f"{name} : le contenu n'est pas celui d'un fichier {suffix[1:].upper()}."
    path = root / dossier_id / "documents" / name
    try:
        # "xb" : création exclusive, un document déjà déposé n'est jamais écrasé.
        with open(path, "xb") as out:
            out.write(data)
    except FileExistsError:
        return f"{name} : un document porte déjà ce nom dans ce dossier."
    try:
        _check_document(root, dossier_id, name)
    except UnreadableDocumentError as error:
        path.unlink()
        return str(error)
    return None


def confirm_empty_pages(root: Path, dossier_id: str, name: str, confirmed: bool) -> None:
    """Le client indique si les pages sans texte d'un document (présent dans list_documents) sont sans importance."""
    pages = _document(root, dossier_id, name)["pages_vides"]
    if pages:
        _write_empty_pages(_empty_pages_file(root, dossier_id, name), pages, confirmed)


def remove_document(root: Path, dossier_id: str, name: str) -> None:
    """Retire un document (présent dans list_documents), pour que le client puisse le remplacer."""
    # La confirmation d'abord : elle ne doit jamais survivre au document et servir au suivant.
    _empty_pages_file(root, dossier_id, name).unlink(missing_ok=True)
    (root / dossier_id / "documents" / name).unlink()


def send_dossier(root: Path, dossier_id: str) -> list[str]:
    """Relit chaque document puis ferme le dépôt. Renvoie les blocages ; liste vide si le dossier est envoyé.

    shortcut: l'envoi ferme le dépôt sans lancer l'analyse ; US-04 la branchera ici.
    """
    names = [document["nom"] for document in list_documents(root, dossier_id)]
    if not names:
        return ["Déposez au moins un document avant d'envoyer le dossier."]
    errors = []
    for name in names:
        try:
            _check_document(root, dossier_id, name)
        except UnreadableDocumentError as error:
            errors.append(str(error))
            continue
        document = _document(root, dossier_id, name)
        if document["pages_vides"] and not document["confirme"]:
            errors.append(f"{name} : confirmez les pages sans texte ou remplacez le document.")
    if not errors:
        sent = {"envoye_le": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        (root / dossier_id / "envoi.json").write_text(json.dumps(sent), encoding="utf-8")
    return errors
