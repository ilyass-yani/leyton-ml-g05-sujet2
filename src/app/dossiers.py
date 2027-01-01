"""Dossiers clients : création, dépôt, contrôle, envoi et analyse des documents (US-01, US-02, US-04).

Rangement, sous `<racine>/` :
- `base.sqlite` : dossiers et documents, tables de `src/schema.sql`, et état du graphe (`src/graph.py`) ;
- `<id>/documents/<fichier>` : les documents déposés, tous lisibles.
Un document existe s'il est dans la base ; un fichier qui n'y est pas est le reste d'un dépôt interrompu.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import tempfile
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from typing import Literal

from src import graph
from src.ingestion import UnreadableDocumentError, ingest_file
from src.models import Source

LOGGER = logging.getLogger(__name__)
SCHEMA = (Path(__file__).resolve().parents[1] / "schema.sql").read_text(encoding="utf-8")
CLOSED = "Ce dossier est déjà envoyé : ses documents ne peuvent plus changer."
MAX_BYTES = 20 * 1024 * 1024
MAX_CLIENT_LENGTH = 200
# Au-delà, l'analyse est signalée en retard : très lente, ou coupée par un arrêt du serveur.
ANALYSIS_DELAY = timedelta(minutes=2)
# Sous la limite d'un chemin complet sous Windows (260 caractères) et d'un nom sous Linux (255 octets).
MAX_NAME_LENGTH = 120
# Premier tri avant la lecture complète, qui refuse les documents illisibles.
SIGNATURES = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}
# Word enregistre un DOCX protégé par mot de passe dans l'ancien conteneur OLE, celui des .doc.
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0"
# Interdits par Windows ; « : » y écrirait le contenu dans un flux caché, absent de la liste.
_FORBIDDEN_IN_NAME = re.compile(r'[<>:"|?*\x00-\x1f]')


def database_path(root: Path) -> Path:
    return root / "base.sqlite"


@contextmanager
def _database(root: Path) -> Iterator[sqlite3.Connection]:
    """Connexion à la base unique : tout est enregistré à la sortie, ou rien en cas d'erreur."""
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(database_path(root))
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_dossier(root: Path, client: str) -> str:
    client = client.strip()
    if not client:
        raise ValueError("Le nom du client est obligatoire.")
    if len(client) > MAX_CLIENT_LENGTH:
        raise ValueError(f"Le nom du client dépasse {MAX_CLIENT_LENGTH} caractères.")
    dossier_id = uuid.uuid4().hex
    with _database(root) as db:
        db.execute("INSERT INTO dossiers (id, client, cree_le) VALUES (?, ?, ?)", (dossier_id, client, _now()))
        (root / dossier_id / "documents").mkdir(parents=True)
    return dossier_id


def get_dossier(root: Path, dossier_id: str) -> dict | None:
    """Ligne du dossier dans la base, ou None s'il est inconnu."""
    with _database(root) as db:
        row = db.execute("SELECT * FROM dossiers WHERE id = ?", (dossier_id,)).fetchone()
    return dict(row) if row else None


def list_sent_dossiers(root: Path) -> list[dict]:
    """Dossiers envoyés par les clients, le plus récent d'abord."""
    with _database(root) as db:
        rows = db.execute("SELECT * FROM dossiers WHERE envoye_le IS NOT NULL ORDER BY envoye_le DESC, client")
        return [dict(row) for row in rows]


def _documents(db: sqlite3.Connection, dossier_id: str) -> list[dict]:
    rows = db.execute(
        "SELECT nom, pages_vides, confirme FROM documents WHERE dossier_id = ? ORDER BY nom", (dossier_id,)
    )
    return [
        {"nom": row["nom"], "pages_vides": json.loads(row["pages_vides"]), "confirme": bool(row["confirme"])}
        for row in rows
    ]


def list_documents(root: Path, dossier_id: str) -> list[dict]:
    """Documents déposés : `nom`, `pages_vides` (numéros) et `confirme` (le client accepte ces pages)."""
    with _database(root) as db:
        return _documents(db, dossier_id)


def _same_file_name(name: str) -> str:
    """Forme commune des noms que Windows ou macOS rangent dans le même fichier (« Essai » et « essai »)."""
    return unicodedata.normalize("NFC", name).casefold()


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
    folder = root / dossier_id
    with tempfile.TemporaryDirectory(dir=folder) as received:
        path = Path(received, name)
        path.write_bytes(data)
        try:
            empty_pages = ingest_file(path, dossier_id).empty_pages
        except UnreadableDocumentError as error:
            return str(error)
        with _database(root) as db:
            # Verrou pris avant de lire : ni envoi du dossier ni autre dépôt entre ces contrôles et l'ajout.
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT envoye_le FROM dossiers WHERE id = ?", (dossier_id,)).fetchone()["envoye_le"]:
                return CLOSED
            if _same_file_name(name) in {_same_file_name(d["nom"]) for d in _documents(db, dossier_id)}:
                return f"{name} : un document porte déjà ce nom dans ce dossier."
            db.execute(
                "INSERT INTO documents (dossier_id, nom, pages_vides) VALUES (?, ?, ?)",
                (dossier_id, name, json.dumps(empty_pages)),
            )
            path.replace(folder / "documents" / name)
    return None


def confirm_empty_pages(root: Path, dossier_id: str, name: str, confirmed: bool) -> None:
    """Le client indique si les pages sans texte d'un document (présent dans list_documents) sont sans importance."""
    with _database(root) as db:
        db.execute(
            "UPDATE documents SET confirme = ? WHERE dossier_id = ? AND nom = ? AND pages_vides <> '[]'",
            (confirmed, dossier_id, name),
        )


def remove_document(root: Path, dossier_id: str, name: str) -> None:
    """Retire un document (présent dans list_documents), pour que le client puisse le remplacer."""
    with _database(root) as db:
        db.execute("DELETE FROM documents WHERE dossier_id = ? AND nom = ?", (dossier_id, name))
        # Dans la transaction : si le fichier ne peut pas être supprimé, le document reste affiché.
        (root / dossier_id / "documents" / name).unlink(missing_ok=True)


def send_dossier(root: Path, dossier_id: str) -> list[str]:
    """Relit chaque document puis ferme le dépôt. Renvoie les blocages ; liste vide si le dossier est envoyé."""
    errors = []
    empty_pages = {}
    for document in list_documents(root, dossier_id):
        name = document["nom"]
        try:
            empty_pages[name] = ingest_file(root / dossier_id / "documents" / name, dossier_id).empty_pages
        except UnreadableDocumentError as error:
            errors.append(str(error))
    with _database(root) as db:
        for name, pages in empty_pages.items():
            # Une confirmation ne vaut que pour les pages que le client a vues.
            db.execute(
                "UPDATE documents SET pages_vides = :pages, confirme = 0"
                " WHERE dossier_id = :dossier_id AND nom = :nom AND pages_vides <> :pages",
                {"pages": json.dumps(pages), "dossier_id": dossier_id, "nom": name},
            )
        documents = _documents(db, dossier_id)
        if not documents:
            return ["Déposez au moins un document avant d'envoyer le dossier."]
        errors += [
            f"{document['nom']} : confirmez les pages sans texte ou remplacez le document."
            for document in documents
            if document["pages_vides"] and not document["confirme"]
        ]
        if not errors:
            db.execute("UPDATE dossiers SET envoye_le = ? WHERE id = ?", (_now(), dossier_id))
    return errors


def record_correction(root: Path, dossier_id: str, source: Source, action: Literal["retrait", "ajout"]) -> None:
    """Garde une copie de la source corrigée : elle reste lisible même si la recherche est refaite (US-11)."""
    with _database(root) as db:
        db.execute(
            "INSERT INTO corrections (dossier_id, source, action, faite_le) VALUES (?, ?, ?, ?)",
            (dossier_id, source.model_dump_json(), action, _now()),
        )


def list_corrections(root: Path, dossier_id: str) -> list[dict]:
    """Corrections du dossier, la plus ancienne d'abord : `source`, `action` et `faite_le`."""
    with _database(root) as db:
        rows = db.execute(
            "SELECT source, action, faite_le FROM corrections WHERE dossier_id = ? ORDER BY id", (dossier_id,)
        )
        return [dict(row) | {"source": Source.model_validate_json(row["source"])} for row in rows]


def list_points(root: Path, dossier_id: str) -> dict[str, dict]:
    """Saisies du consultant sur les points de différence (US-13) : notion -> `anglais` (liste) et `choix`."""
    with _database(root) as db:
        rows = db.execute("SELECT notion, anglais, choix FROM points_difference WHERE dossier_id = ?", (dossier_id,))
        return {row["notion"]: {"anglais": json.loads(row["anglais"]), "choix": row["choix"]} for row in rows}


def save_english(root: Path, dossier_id: str, notion: str, english: list[str]) -> None:
    """Équivalents anglais d'une notion ; s'ils changent, le choix fait avec les anciens est effacé."""
    with _database(root) as db:
        db.execute(
            "INSERT INTO points_difference (dossier_id, notion, anglais) VALUES (?, ?, ?)"
            " ON CONFLICT (dossier_id, notion) DO UPDATE SET anglais = excluded.anglais, choix = NULL"
            " WHERE anglais <> excluded.anglais",
            (dossier_id, notion, json.dumps(english, ensure_ascii=False)),
        )


def save_choice(root: Path, dossier_id: str, notion: str, choice: Literal["confirme", "rejete"]) -> None:
    """Choix du consultant sur un point de différence, dont les équivalents anglais sont déjà enregistrés."""
    with _database(root) as db:
        db.execute(
            "UPDATE points_difference SET choix = ? WHERE dossier_id = ? AND notion = ?", (choice, dossier_id, notion)
        )


def ask_choices_again(root: Path, dossier_id: str) -> None:
    """Les sources retenues changent (profil rouvert, ancienne version restaurée) : une confirmation est à refaire, un rejet reste."""
    with _database(root) as db:
        db.execute(
            "UPDATE points_difference SET choix = 'a_reconfirmer' WHERE dossier_id = ? AND choix = 'confirme'",
            (dossier_id,),
        )


def validate_report(root: Path, dossier_id: str, version: str) -> bool:
    """Valide le rapport et garde la date ; False si `version` n'est plus celle à valider (US-18)."""
    if not graph.validate_report(database_path(root), dossier_id, version):
        return False
    with _database(root) as db:
        db.execute("UPDATE dossiers SET valide_le = ? WHERE id = ?", (_now(), dossier_id))
    return True


def edit_report(root: Path, dossier_id: str, version: str, target: str, text: str) -> bool:
    """Modifie le rapport ; False si `version` n'est plus la dernière. Une validation est alors à refaire (US-18)."""
    if not graph.edit_report(database_path(root), dossier_id, version, target, text):
        return False
    if not graph.read_search_results(database_path(root), dossier_id).validated:
        with _database(root) as db:
            db.execute("UPDATE dossiers SET valide_le = NULL WHERE id = ?", (dossier_id,))
    return True


def rewrite_report(root: Path, dossier_id: str, version: str) -> str | None:
    """Reformule l'état de l'art (US-21) ; None si c'est enregistré, sinon le message d'échec. À valider ensuite."""
    error = graph.rewrite_report(database_path(root), dossier_id, version)
    if error is None:
        with _database(root) as db:
            db.execute("UPDATE dossiers SET valide_le = NULL WHERE id = ?", (dossier_id,))
    return error


def restore_version(root: Path, dossier_id: str, version: str, restored: str) -> bool:
    """Restaure une ancienne version du rapport (US-19) ; elle est à valider, même si elle l'avait été."""
    database = database_path(root)
    before = graph.read_search_results(database, dossier_id).ranking
    if not graph.restore_version(database, dossier_id, version, restored):
        return False
    if graph.read_search_results(database, dossier_id).ranking != before:
        ask_choices_again(root, dossier_id)
    with _database(root) as db:
        db.execute("UPDATE dossiers SET valide_le = NULL WHERE id = ?", (dossier_id,))
    return True


def reopen_profile(root: Path, dossier_id: str) -> None:
    """Rouvre un profil validé : les confirmations et la validation du rapport sont à refaire."""
    # En premier : si la suite échoue, il reste au pire une confirmation à refaire.
    ask_choices_again(root, dossier_id)
    with _database(root) as db:
        db.execute("UPDATE dossiers SET valide_le = NULL WHERE id = ?", (dossier_id,))
    graph.reopen_profile(database_path(root), dossier_id)


def analyze_dossier(root: Path, dossier_id: str) -> str | None:
    """Analyse un dossier envoyé. Renvoie None si son profil est prêt, sinon le message d'échec."""
    documents = [root / dossier_id / "documents" / d["nom"] for d in list_documents(root, dossier_id)]
    try:
        graph.analyze(database_path(root), dossier_id, documents)
    except Exception as error:
        LOGGER.exception("Échec de l'analyse du dossier %s", dossier_id)
        if isinstance(error, UnreadableDocumentError):
            return str(error)
        return "L'analyse a échoué. Le détail est dans le journal du serveur."
    return None


def analysis_status(
    dossier: dict, progress: graph.Progress
) -> Literal["faite", "echouee", "en_cours", "en_retard"]:
    """Où en est l'analyse d'un dossier envoyé (ligne de get_dossier)."""
    if progress.review.profile:
        return "faite"
    if progress.failed:
        return "echouee"
    started = datetime.fromisoformat(progress.updated_at or dossier["envoye_le"])
    return "en_cours" if datetime.now(timezone.utc) - started < ANALYSIS_DELAY else "en_retard"
