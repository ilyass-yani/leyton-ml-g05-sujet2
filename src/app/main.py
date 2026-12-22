"""Application web : vue client et vue consultant (FastAPI + Jinja2 + HTMX).

Lancer depuis la racine du dépôt : `python -m uvicorn src.app.main:app --reload`
"""

from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from src.app import dossiers

app = FastAPI(title="Rapports techniques justificatifs CIR/CII")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
# Dates stockées en ISO (UTC), affichées en JJ/MM/AAAA à l'heure locale.
templates.env.filters["date_fr"] = lambda iso: datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y")
CLOSED = "Ce dossier est déjà envoyé : ses documents ne peuvent plus changer."
# Hors du suivi git (data/private/ est ignoré) ; les tests remplacent ce chemin.
app.state.dossiers_root = Path(__file__).resolve().parents[2] / "data" / "private" / "dossiers"


def _dossier_or_404(dossier_id: str) -> dict:
    meta = dossiers.get_dossier(app.state.dossiers_root, dossier_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable.")
    return meta


def _render(
    request: Request, template: str, dossier_id: str, errors: list[str], status_code: int = 200
) -> HTMLResponse:
    """Page du dossier, ou son fragment HTMX `_documents.html`, dans l'état actuel du disque."""
    documents = dossiers.list_documents(app.state.dossiers_root, dossier_id)
    context = {
        "dossier_id": dossier_id,
        "dossier": _dossier_or_404(dossier_id),
        "documents": documents,
        "a_confirmer": any(d["pages_vides"] and not d["confirme"] for d in documents),
        "errors": errors,
    }
    return templates.TemplateResponse(request, template, context, status_code=status_code)


def _document_or_404(dossier_id: str, name: str) -> None:
    """Le nom vient du navigateur : seul un document de la liste est accepté, jamais un chemin."""
    if name not in [d["nom"] for d in dossiers.list_documents(app.state.dossiers_root, dossier_id)]:
        raise HTTPException(status_code=404, detail="Document introuvable.")


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html")


@app.post("/dossiers")
def create_dossier(request: Request, client: str = Form("")):
    try:
        dossier_id = dossiers.create_dossier(app.state.dossiers_root, client)
    except ValueError as error:
        return templates.TemplateResponse(
            request, "index.html", {"error": str(error), "client": client}, status_code=400
        )
    return RedirectResponse(f"/dossiers/{dossier_id}", status_code=303)


@app.get("/dossiers/{dossier_id}", response_class=HTMLResponse)
def show_dossier(request: Request, dossier_id: str) -> HTMLResponse:
    _dossier_or_404(dossier_id)
    return _render(request, "dossier.html", dossier_id, [])


@app.post("/dossiers/{dossier_id}/documents", response_class=HTMLResponse)
async def upload_documents(
    request: Request, dossier_id: str, files: list[UploadFile]
) -> HTMLResponse:
    """Dépose plusieurs fichiers ; renvoie le fragment HTMX de la liste, avec un message par refus."""
    if _dossier_or_404(dossier_id)["envoye_le"]:
        return _render(request, "_documents.html", dossier_id, [CLOSED])
    root = app.state.dossiers_root
    errors = []
    for upload in files:
        # Lire une unité de plus que la limite suffit à détecter un fichier trop gros.
        data = await upload.read(dossiers.MAX_BYTES + 1)
        # Le document est lu en entier : hors de la boucle, pour ne pas bloquer les autres pages.
        error = await run_in_threadpool(
            dossiers.save_document, root, dossier_id, upload.filename or "", data
        )
        if error:
            errors.append(error)
    return _render(request, "_documents.html", dossier_id, errors)


@app.post("/dossiers/{dossier_id}/documents/confirmer", response_class=HTMLResponse)
def confirm_empty_pages(
    request: Request, dossier_id: str, nom: str = Form(), confirme: bool = Form(False)
) -> HTMLResponse:
    if _dossier_or_404(dossier_id)["envoye_le"]:
        return _render(request, "_documents.html", dossier_id, [CLOSED])
    _document_or_404(dossier_id, nom)
    dossiers.confirm_empty_pages(app.state.dossiers_root, dossier_id, nom, confirme)
    return _render(request, "_documents.html", dossier_id, [])


@app.post("/dossiers/{dossier_id}/documents/retirer", response_class=HTMLResponse)
def remove_document(request: Request, dossier_id: str, nom: str = Form()) -> HTMLResponse:
    if _dossier_or_404(dossier_id)["envoye_le"]:
        return _render(request, "_documents.html", dossier_id, [CLOSED])
    _document_or_404(dossier_id, nom)
    dossiers.remove_document(app.state.dossiers_root, dossier_id, nom)
    return _render(request, "_documents.html", dossier_id, [])


@app.post("/dossiers/{dossier_id}/envoi")
def send_dossier(request: Request, dossier_id: str):
    if not _dossier_or_404(dossier_id)["envoye_le"]:
        errors = dossiers.send_dossier(app.state.dossiers_root, dossier_id)
        if errors:
            return _render(request, "dossier.html", dossier_id, errors, status_code=400)
    return RedirectResponse(f"/dossiers/{dossier_id}", status_code=303)
