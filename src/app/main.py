"""Application web : vue client et vue consultant (FastAPI + Jinja2 + HTMX).

Lancer depuis la racine du dépôt : `python -m uvicorn src.app.main:app --reload`
"""

import tempfile
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from src import graph, llm
from src.app import dossiers
from src.app.profil import DATE_FORMAT, correct_profile
from src.generation.cir import EMPTY, DraftSentence, compare_drafts
from src.generation.differences import Notion, compare_notions
from src.generation.report import Report, write_docx
from src.models import GeneratedText, ProjectProfile, ReportSentence, Source, Step
from src.search.collection import Candidate
from src.search.rerank import RankedCandidate
from src.verification.alerte import check

app = FastAPI(title="Rapports techniques justificatifs CIR/CII")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
# Dates stockées en ISO (UTC), affichées en JJ/MM/AAAA à l'heure locale.
templates.env.filters["date_fr"] = lambda iso: datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y")
templates.env.filters["date_heure_fr"] = lambda iso: datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y à %H:%M:%S")
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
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
    analyse = dossiers.analysis_status(dossier, progress)
    return {
        "steps": STEPS,
        "step": progress.step,
        "reached": list(STEPS).index(progress.step),
        "has_sources": progress.has_sources,
        "analyse": analyse,
        # Change dès que le fragment afficherait autre chose.
        "key": f"{progress.step}-{analyse}-{int(progress.has_sources)}",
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
    if vu == tracking["key"]:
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
    validated: bool = False,
    errors: list[str] | None = None,
    date_debut: str | None = None,
    search: graph.SearchReview | None = None,
    analyse: str = "faite",
) -> HTMLResponse:
    """Écran du profil ; `date_debut` : la saisie du consultant, réaffichée même si elle est refusée."""
    if date_debut is None:
        known = profile and profile.date_debut
        date_debut = known.value.strftime(DATE_FORMAT) if known else ""
    context = {
        "dossier": dossier,
        "profile": profile,
        "valide": validated,
        "errors": errors,
        "date_debut": date_debut,
        "search": search,
        "analyse": analyse,
    }
    return templates.TemplateResponse(request, "profil.html", context, status_code=400 if errors else 200)


@app.get("/consultant", response_class=HTMLResponse)
def list_sent_dossiers(request: Request) -> HTMLResponse:
    root = app.state.dossiers_root
    database = dossiers.database_path(root)
    sent = []
    for dossier in dossiers.list_sent_dossiers(root):
        progress = _progress(dossier["id"])
        analyse = dossiers.analysis_status(dossier, progress)
        sent.append((dossier, analyse, progress.review, graph.read_search_results(database, dossier["id"])))
    return templates.TemplateResponse(request, "consultant.html", {"dossiers": sent})


@app.get("/consultant/{dossier_id}", response_class=HTMLResponse)
def show_profile(request: Request, dossier_id: str) -> HTMLResponse:
    dossier = _sent_dossier_or_404(dossier_id)
    database = dossiers.database_path(app.state.dossiers_root)
    progress = _progress(dossier_id)
    return _render_profile(
        request,
        dossier,
        *progress.review,
        search=graph.read_search_results(database, dossier_id),
        analyse=dossiers.analysis_status(dossier, progress),
    )


def _render_review(
    request: Request,
    template: str,
    dossier: dict,
    name: str,
    sentences: list[DraftSentence] | None,
    chosen: str | None,
    missing: str,
    context: dict,
    sources: Sequence[Source] = (),
) -> HTMLResponse:
    """Écran `relecture.html` : `sentences` à gauche (None : `missing` dit pourquoi), source de `chosen` à droite."""
    sentence = next((s for s in sentences or [] if s.sentence_id == chosen), None)
    error = None
    if sentences is None:
        error = missing
    elif chosen is not None and sentence is None:
        error = f"{name.capitalize()} introuvable : cette page a changé depuis son ouverture."
    elif sentence and sentence.passage is None and sentence.needs_source:
        error = (
            f"Source introuvable : le passage {sentence.passage_id} n'existe pas ou ne contient pas cette {name}. "
            "Ne l'utilisez pas sans la vérifier dans le document."
        )
    context |= {
        "dossier": dossier,
        # Pas l'adresse de la requête : un refus s'affiche en réponse à un formulaire envoyé ailleurs.
        "page": f"/consultant/{dossier['id']}/{Path(template).stem}",
        "name": name,
        "ready": sentences is not None,
        "error": error,
        "sentence": sentence,
        # None pour un texte tiré d'un document client.
        "source": next((s for s in sources if sentence and s.source_id == sentence.source_id), None),
    }
    return templates.TemplateResponse(request, template, context, status_code=404 if error else 200)


def _render_draft(
    request: Request,
    dossier_id: str,
    phrase: str | None,
    rewritten: str = "",
    saved: bool = False,
    refused: str | None = None,
    rewriting_error: str | None = None,
) -> HTMLResponse:
    """Page du brouillon ; `rewritten` : reformulation de `phrase` à comparer à son passage (US-14).

    `saved` : `phrase` vient d'être enregistrée, elle est comparée de la même façon.
    `refused` : texte qui n'a pas pu être enregistré, réaffiché pour ne pas le perdre.
    `rewriting_error` : pourquoi l'état de l'art n'a pas été reformulé (US-21).
    """
    dossier = _sent_dossier_or_404(dossier_id)
    search = graph.read_search_results(dossiers.database_path(app.state.dossiers_root), dossier_id)
    draft = search.draft if search.complete else None
    sentences = [s for section in draft for cell in section.cells for s in cell.sentences] if draft else None
    missing = "Ce dossier n'a pas de brouillon : il est créé une fois le profil validé et la recherche terminée."
    sentence = next((s for s in sentences or [] if s.sentence_id == phrase), None)
    verified = None
    if saved and sentence:
        rewritten = sentence.text
    if rewritten and sentence and sentence.passage:
        verified = {"text": rewritten, "status": check(sentence.passage.text, sentence.quote, rewritten), "saved": saved}
    art = search.report["art"] if draft and search.report else []
    context = {
        "draft": draft,
        "empty": EMPTY,
        "empty_cells": sum(not cell.sentences for section in draft or [] for cell in section.cells),
        "chosen": phrase,
        "verified": verified,
        "validated": search.validated,
        "version": search.version,
        "refused": refused,
        "rewriting_error": rewriting_error,
        "extracts": sum(isinstance(text, ReportSentence) for text in art) if llm.configured() else 0,
        "generated": sum(isinstance(text, GeneratedText) for text in art),
    }
    response = _render_review(
        request, "brouillon.html", dossier, "phrase", sentences, phrase, missing, context, search.sources
    )
    if refused is not None:
        response.status_code = 409
    if rewriting_error:
        response.status_code = 503
    return response


@app.get("/consultant/{dossier_id}/brouillon", response_class=HTMLResponse)
def show_draft(
    request: Request, dossier_id: str, phrase: str | None = None, enregistre: bool = False
) -> HTMLResponse:
    return _render_draft(request, dossier_id, phrase, saved=enregistre)


@app.post("/consultant/{dossier_id}/brouillon", response_class=HTMLResponse)
def verify_rewriting(request: Request, dossier_id: str, phrase: str = Form(), texte: str = Form("")) -> HTMLResponse:
    """Compare une reformulation à son passage, sans l'enregistrer."""
    return _render_draft(request, dossier_id, phrase, texte.strip())


@app.post("/consultant/{dossier_id}/brouillon/texte")
def edit_draft(
    request: Request,
    dossier_id: str,
    version: str = Form(""),
    phrase: str = Form(),
    texte: str = Form(""),
    retirer: bool = Form(False),
):
    """Enregistre le texte d'une phrase, ou d'une case vide, dans le rapport (US-18)."""
    _sent_dossier_or_404(dossier_id)
    page = f"/consultant/{dossier_id}/brouillon"
    text = "" if retirer else " ".join(texte.split())
    if not text and not retirer:
        return RedirectResponse(page, status_code=303)
    if not dossiers.edit_report(app.state.dossiers_root, dossier_id, version, phrase, text):
        return _render_draft(request, dossier_id, None, refused=text)
    target = quote(phrase)
    if retirer:
        return RedirectResponse(f"{page}#{target.rpartition('-')[0]}", status_code=303)
    if target.count("-") == 1:  # une case vide : son texte est maintenant sa première phrase
        return RedirectResponse(f"{page}#{target}-1", status_code=303)
    return RedirectResponse(f"{page}?phrase={target}&enregistre=1#{target}", status_code=303)


@app.post("/consultant/{dossier_id}/reformulation")
def rewrite_report(request: Request, dossier_id: str, version: str = Form("")):
    """Reformule en français les extraits de l'état de l'art, avec le LLM configuré (US-21)."""
    _sent_dossier_or_404(dossier_id)
    error = dossiers.rewrite_report(app.state.dossiers_root, dossier_id, version)
    if error:
        return _render_draft(request, dossier_id, None, rewriting_error=error)
    return RedirectResponse(f"/consultant/{dossier_id}/brouillon", status_code=303)


@app.post("/consultant/{dossier_id}/validation")
def validate_report(request: Request, dossier_id: str, version: str = Form("")):
    """Validation explicite du rapport par le consultant (US-18)."""
    _sent_dossier_or_404(dossier_id)
    if not dossiers.validate_report(app.state.dossiers_root, dossier_id, version):
        return _render_draft(request, dossier_id, None, refused="")
    return RedirectResponse(f"/consultant/{dossier_id}/brouillon", status_code=303)


@app.get("/consultant/{dossier_id}/rapport.docx")
def export_report(request: Request, dossier_id: str) -> Response:
    """Rapport actuel au format Word (US-20), marqué « brouillon » tant qu'il n'est pas validé."""
    dossier = _sent_dossier_or_404(dossier_id)
    search = graph.read_search_results(dossiers.database_path(app.state.dossiers_root), dossier_id)
    if not search.complete or search.report is None:
        return _render_draft(request, dossier_id, None)
    report = Report(
        dossier_id,
        f"Rapport CIR 2025 : {dossier['client']}",
        search.report,
        search.passages,
        [
            RankedCandidate(Candidate(source.source_id, source), ranked.score, rank)
            for rank, (source, ranked) in enumerate(search.ranking, start=1)
        ],
        validated=search.validated,
    )
    with tempfile.TemporaryDirectory() as folder:
        data = write_docx(report, Path(folder) / "rapport.docx").read_bytes()
    name = f"Rapport CIR - {dossier['client']}{'' if search.validated else ' - brouillon'}.docx"
    return Response(
        data, media_type=DOCX_TYPE, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"}
    )


def _render_history(request: Request, dossier_id: str, version: str | None, error: str | None = None) -> HTMLResponse:
    """Versions du rapport (US-19) ; `version` : celle à afficher, avec ce qui a changé depuis la précédente."""
    dossier = _sent_dossier_or_404(dossier_id)
    database = dossiers.database_path(app.state.dossiers_root)
    versions = graph.list_versions(database, dossier_id)
    shown = next((item for item in versions if item.version == version), None)
    if version is not None and shown is None:
        raise HTTPException(status_code=404, detail="Version introuvable.")
    draft = changes = None
    if shown:
        draft = graph.read_search_results(database, dossier_id, shown.version).draft
        previous = next((item for item in versions if item.number == shown.number - 1), None)
        if previous:
            changes = compare_drafts(graph.read_search_results(database, dossier_id, previous.version).draft, draft)
    context = {
        "dossier": dossier,
        "versions": versions,
        "current": graph.read_search_results(database, dossier_id).version,
        "shown": shown,
        "draft": draft,
        "changes": changes,
        "empty": EMPTY,
        "error": error,
    }
    return templates.TemplateResponse(request, "historique.html", context, status_code=409 if error else 200)


@app.get("/consultant/{dossier_id}/historique", response_class=HTMLResponse)
def show_history(request: Request, dossier_id: str, version: str | None = None) -> HTMLResponse:
    return _render_history(request, dossier_id, version)


@app.post("/consultant/{dossier_id}/historique/restaurer")
def restore_version(request: Request, dossier_id: str, version: str = Form(""), restauree: str = Form()):
    _sent_dossier_or_404(dossier_id)
    if not dossiers.restore_version(app.state.dossiers_root, dossier_id, version, restauree):
        error = "Rien n'a été restauré : le dossier a changé depuis l'ouverture de cette page, ou une recherche est en cours."
        return _render_history(request, dossier_id, None, error)
    return RedirectResponse(f"/consultant/{dossier_id}/brouillon", status_code=303)


def _notions(dossier_id: str) -> tuple[list[Notion] | None, int]:
    """Notions du client comparées aux sources (None : recherche pas terminée), et nombre de sources retenues."""
    root = app.state.dossiers_root
    search = graph.read_search_results(dossiers.database_path(root), dossier_id)
    if not search.complete:
        return None, 0
    profile = graph.read_profile(dossiers.database_path(root), dossier_id).profile
    english = {notion: point["anglais"] for notion, point in dossiers.list_points(root, dossier_id).items()}
    retained = [source for source, _ in search.ranking]
    return compare_notions(profile, search.passages, retained, search.others, english), len(retained)


def _notion(dossier_id: str, text: str) -> Notion | None:
    """None si la page est restée ouverte pendant que le profil changeait : il n'y a alors rien à enregistrer."""
    return next((notion for notion in _notions(dossier_id)[0] or [] if notion.sentence.text == text), None)


def _back_to_notion(dossier_id: str, notion: Notion | None) -> RedirectResponse:
    anchor = f"#{notion.sentence.sentence_id}" if notion else ""
    return RedirectResponse(f"/consultant/{dossier_id}/differences{anchor}", status_code=303)


@app.get("/consultant/{dossier_id}/differences", response_class=HTMLResponse)
def show_differences(request: Request, dossier_id: str, notion: str | None = None) -> HTMLResponse:
    """Points de différence possibles (US-13)."""
    dossier = _sent_dossier_or_404(dossier_id)
    notions, retained = _notions(dossier_id)
    sentences = None if notions is None else [item.sentence for item in notions]
    missing = "Pas encore de comparaison : elle est faite une fois le profil validé et la recherche terminée."
    points = dossiers.list_points(app.state.dossiers_root, dossier_id)
    context = {"notions": notions, "retained": retained, "points": points}
    return _render_review(request, "differences.html", dossier, "notion", sentences, notion, missing, context)


@app.post("/consultant/{dossier_id}/differences/anglais")
def save_english(dossier_id: str, notion: str = Form(), anglais: str = Form("")) -> RedirectResponse:
    _sent_dossier_or_404(dossier_id)
    found = _notion(dossier_id, notion)
    if found:
        terms = dict.fromkeys(filter(None, (" ".join(term.split()) for term in anglais.split(";"))))
        dossiers.save_english(app.state.dossiers_root, dossier_id, notion, list(terms))
    return _back_to_notion(dossier_id, found)


@app.post("/consultant/{dossier_id}/differences/choix")
def save_choice(
    dossier_id: str, notion: str = Form(), choix: Literal["confirme", "rejete"] = Form()
) -> RedirectResponse:
    _sent_dossier_or_404(dossier_id)
    found = _notion(dossier_id, notion)
    if found and found.status == "possible":
        dossiers.save_choice(app.state.dossiers_root, dossier_id, notion, choix)
    return _back_to_notion(dossier_id, found)


@app.post("/consultant/{dossier_id}/analyse")
def analyze_dossier(request: Request, dossier_id: str):
    """Relance une analyse qui a échoué ou qui a été interrompue."""
    dossier = _sent_dossier_or_404(dossier_id)
    error = dossiers.analyze_dossier(app.state.dossiers_root, dossier_id)
    if error:
        return _render_profile(request, dossier, None, errors=[error], analyse="echouee")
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
    database = dossiers.database_path(app.state.dossiers_root)
    proposed, validated = graph.read_profile(database, dossier_id)
    if proposed and not validated:
        profile, errors = correct_profile(proposed, objectif, date_debut, verrous, mots_cles_fr, mots_cles_en)
        if errors:
            return _render_profile(request, dossier, profile, errors=errors, date_debut=date_debut)
        graph.validate_profile(database, dossier_id, profile)
    return RedirectResponse(f"/consultant/{dossier_id}", status_code=303)


@app.post("/consultant/{dossier_id}/profil/rouvrir")
def reopen_profile(dossier_id: str) -> RedirectResponse:
    _sent_dossier_or_404(dossier_id)
    database = dossiers.database_path(app.state.dossiers_root)
    if graph.read_profile(database, dossier_id).validated:
        dossiers.reopen_profile(app.state.dossiers_root, dossier_id)
    return RedirectResponse(f"/consultant/{dossier_id}", status_code=303)
