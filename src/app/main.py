"""Application web : vue client et vue consultant (FastAPI + Jinja2 + HTMX).

Lancer depuis la racine du dépôt : `python -m uvicorn src.app.main:app --reload`
"""

from datetime import datetime
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from src import graph
from src.app import dossiers
from src.app.profil import DATE_FORMAT, correct_profile
from src.models import ProjectProfile, Step

app = FastAPI(title="Rapports techniques justificatifs CIR/CII")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
# Dates stockées en ISO (UTC), affichées en JJ/MM/AAAA à l'heure locale.
templates.env.filters["date_fr"] = lambda iso: datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y")
# Base SQLite et documents, hors du suivi git (data/private/ est ignoré) ; les tests remplacent ce chemin.
app.state.dossiers_root = Path(__file__).resolve().parents[2] / "data" / "private" / "dossiers"
# Étapes montrées au client, dans l'ordre.
STEPS: dict[Step, str] = {
    "depose": "Déposé",
    "analyse": "Analysé",
    "sources_trouvees": "Sources trouvées",
    "rapport_pret": "Rapport prêt",
    "valide": "Validé",
}


def _dossier_or_404(dossier_id: str) -> dict:
    meta = dossiers.get_dossier(app.state.dossiers_root, dossier_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable.")
    return meta


def _progress(dossier_id: str) -> graph.Progress:
    return graph.read_progress(dossiers.database_path(app.state.dossiers_root), dossier_id)


def _tracking(dossier: dict) -> dict:
    """Ce que `_suivi.html` affiche d'un dossier envoyé."""
    progress = _progress(dossier["id"])
    return {
        "steps": STEPS,
        "step": progress.step,
        "reached": list(STEPS).index(progress.step),
        "analyse": dossiers.analysis_status(dossier, progress),
    }


def _render(
    request: Request, template: str, dossier_id: str, errors: list[str], status_code: int = 200
) -> HTMLResponse:
    """Page du dossier, ou son fragment HTMX `_documents.html`, dans son état actuel."""
    documents = dossiers.list_documents(app.state.dossiers_root, dossier_id)
    dossier = _dossier_or_404(dossier_id)
    context = {
        "dossier_id": dossier_id,
        "dossier": dossier,
        "documents": documents,
        "a_confirmer": any(d["pages_vides"] and not d["confirme"] for d in documents),
        "errors": errors,
        **(_tracking(dossier) if dossier["envoye_le"] else {}),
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
        return _render(request, "_documents.html", dossier_id, [dossiers.CLOSED])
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
        return _render(request, "_documents.html", dossier_id, [dossiers.CLOSED])
    _document_or_404(dossier_id, nom)
    dossiers.confirm_empty_pages(app.state.dossiers_root, dossier_id, nom, confirme)
    return _render(request, "_documents.html", dossier_id, [])


@app.post("/dossiers/{dossier_id}/documents/retirer", response_class=HTMLResponse)
def remove_document(request: Request, dossier_id: str, nom: str = Form()) -> HTMLResponse:
    if _dossier_or_404(dossier_id)["envoye_le"]:
        return _render(request, "_documents.html", dossier_id, [dossiers.CLOSED])
    _document_or_404(dossier_id, nom)
    dossiers.remove_document(app.state.dossiers_root, dossier_id, nom)
    return _render(request, "_documents.html", dossier_id, [])


@app.post("/dossiers/{dossier_id}/envoi")
def send_dossier(request: Request, dossier_id: str, background: BackgroundTasks):
    if not _dossier_or_404(dossier_id)["envoye_le"]:
        errors = dossiers.send_dossier(app.state.dossiers_root, dossier_id)
        if errors:
            return _render(request, "dossier.html", dossier_id, errors, status_code=400)
        # Après la réponse : le client n'attend pas, la page suit l'analyse.
        background.add_task(dossiers.analyze_dossier, app.state.dossiers_root, dossier_id)
    return RedirectResponse(f"/dossiers/{dossier_id}", status_code=303)


@app.get("/dossiers/{dossier_id}/suivi", response_class=HTMLResponse)
def track_dossier(request: Request, dossier_id: str, vu: str = "") -> Response:
    """Fragment HTMX du suivi, ou 204 si la page montre déjà cet état (`vu`)."""
    dossier = _sent_dossier_or_404(dossier_id)
    tracking = _tracking(dossier)
    if vu == f"{tracking['step']}-{tracking['analyse']}":
        return Response(status_code=204)
    return templates.TemplateResponse(request, "_suivi.html", {"dossier": dossier, **tracking})


def _sent_dossier_or_404(dossier_id: str) -> dict:
    meta = _dossier_or_404(dossier_id)
    if not meta["envoye_le"]:
        raise HTTPException(status_code=404, detail="Ce dossier n'est pas encore envoyé par le client.")
    return meta


def _render_profile(
    request: Request,
    dossier: dict,
    profile: ProjectProfile | None,
    analyse: str = "faite",
    validated: bool = False,
    errors: list[str] | None = None,
    date_debut: str | None = None,
) -> HTMLResponse:
    """Écran du profil ; `date_debut` : la saisie du consultant, réaffichée même si elle est refusée."""
    if date_debut is None:
        known = profile and profile.date_debut
        date_debut = known.value.strftime(DATE_FORMAT) if known else ""
    context = {
        "dossier": dossier,
        "profile": profile,
        "analyse": analyse,
        "valide": validated,
        "errors": errors,
        "date_debut": date_debut,
    }
    return templates.TemplateResponse(request, "profil.html", context, status_code=400 if errors else 200)


@app.get("/consultant", response_class=HTMLResponse)
def list_sent_dossiers(request: Request) -> HTMLResponse:
    sent = []
    for dossier in dossiers.list_sent_dossiers(app.state.dossiers_root):
        progress = _progress(dossier["id"])
        sent.append((dossier, dossiers.analysis_status(dossier, progress), progress.validated))
    return templates.TemplateResponse(request, "consultant.html", {"dossiers": sent})


@app.get("/consultant/{dossier_id}", response_class=HTMLResponse)
def show_profile(request: Request, dossier_id: str) -> HTMLResponse:
    dossier = _sent_dossier_or_404(dossier_id)
    progress = _progress(dossier_id)
    analyse = dossiers.analysis_status(dossier, progress)
    return _render_profile(request, dossier, progress.profile, analyse, progress.validated)


@app.post("/consultant/{dossier_id}/analyse")
def analyze_dossier(request: Request, dossier_id: str):
    """Relance une analyse qui a échoué ou qui a été interrompue."""
    dossier = _sent_dossier_or_404(dossier_id)
    error = dossiers.analyze_dossier(app.state.dossiers_root, dossier_id)
    if error:
        return _render_profile(request, dossier, None, "echouee", errors=[error])
    return RedirectResponse(f"/consultant/{dossier_id}", status_code=303)


@app.post("/consultant/{dossier_id}/profil")
def validate_profile(
    request: Request,
    dossier_id: str,
    objectif: str = Form(""),
    date_debut: str = Form(""),
    verrous: list[str] = Form([]),
    mots_cles_fr: list[str] = Form([]),
    mots_cles_en: list[str] = Form([]),
):
    dossier = _sent_dossier_or_404(dossier_id)
    progress = _progress(dossier_id)
    if progress.profile and not progress.validated:
        profile, errors = correct_profile(progress.profile, objectif, date_debut, verrous, mots_cles_fr, mots_cles_en)
        if errors:
            return _render_profile(request, dossier, profile, errors=errors, date_debut=date_debut)
        graph.validate_profile(dossiers.database_path(app.state.dossiers_root), dossier_id, profile)
    return RedirectResponse(f"/consultant/{dossier_id}", status_code=303)


@app.post("/consultant/{dossier_id}/profil/rouvrir")
def reopen_profile(dossier_id: str) -> RedirectResponse:
    _sent_dossier_or_404(dossier_id)
    if _progress(dossier_id).validated:
        graph.reopen_profile(dossiers.database_path(app.state.dossiers_root), dossier_id)
    return RedirectResponse(f"/consultant/{dossier_id}", status_code=303)
