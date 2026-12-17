"""Application web : vue client et vue consultant (FastAPI + Jinja2 + HTMX).

Lancer depuis la racine du dépôt : `python -m uvicorn src.app.main:app --reload`
"""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

app = FastAPI(title="Rapports techniques justificatifs CIR/CII")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html")
