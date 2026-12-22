"""Application web : vue client et vue consultant (FastAPI + Jinja2 + HTMX).

Lancer depuis la racine du dépôt : `python -m uvicorn src.app.main:app --reload`
"""

from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from src.app import dossiers

app = FastAPI(title="Rapports techniques justificatifs CIR/CII")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
# Hors du suivi git (data/private/ est ignoré) ; les tests remplacent ce chemin.
app.state.dossiers_root = Path(__file__).resolve().parents[2] / "data" / "private" / "dossiers"


def _dossier_or_404(dossier_id: str) -> dict:
    meta = dossiers.get_dossier(app.state.dossiers_root, dossier_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable.")
    return meta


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
    meta = _dossier_or_404(dossier_id)
    context = {
        "dossier_id": dossier_id,
        "dossier": meta,
        "documents": dossiers.list_documents(app.state.dossiers_root, dossier_id),
        "errors": [],
    }
    return templates.TemplateResponse(request, "dossier.html", context)


@app.post("/dossiers/{dossier_id}/documents", response_class=HTMLResponse)
async def upload_documents(
    request: Request, dossier_id: str, files: list[UploadFile]
) -> HTMLResponse:
    """Dépose plusieurs fichiers ; renvoie le fragment HTMX de la liste, avec un message par refus."""
    _dossier_or_404(dossier_id)
    root = app.state.dossiers_root
    errors = []
    for upload in files:
        # Lire une unité de plus que la limite suffit à détecter un fichier trop gros.
        data = await upload.read(dossiers.MAX_BYTES + 1)
        error = dossiers.save_document(root, dossier_id, upload.filename or "", data)
        if error:
            errors.append(error)
    context = {
        "dossier_id": dossier_id,
        "documents": dossiers.list_documents(root, dossier_id),
        "errors": errors,
    }
    return templates.TemplateResponse(request, "_documents.html", context)
