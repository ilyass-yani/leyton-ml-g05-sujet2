"""Transforme BACKLOG.md en issues.json prêt pour `gh issue create`.

Usage :
    python build_issues.py            # lit ./BACKLOG.md, écrit ./issues.json
    python build_issues.py chemin.md  # autre fichier source

Sortie : un objet JSON avec `labels`, `milestones`, `issues`.
Chaque issue = {title, body, labels[], milestone}.
Une issue par EPIC + une issue par user story + une issue par risque.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MILESTONES = [
    ("M0 — Cadrage et données", "2026-12-06", "Un membre extérieur comprend le projet en lisant le README"),
    ("M1 — Pipeline E2E v0", "2026-12-20", "Les 3 dossiers de dev donnent un rapport sans intervention manuelle"),
    ("M2 — Brique ML évaluée", "2027-01-03", "Le cross-encoder ou l'hybride bat BM25 de façon mesurable, ou l'échec est documenté"),
    ("M3 — Rédaction sourcée vérifiée", "2027-01-10", "0 référence inexistante, moins de 5 % d'affirmations non soutenues"),
    ("M4 — Évaluation et comparaison", "2027-01-14", "Chaque affirmation de la soutenance est adossée à un chiffre"),
    ("M5 — Interface et documentation", "2027-01-18", "Une personne extérieure lance l'app en moins de 10 min depuis le README"),
    ("M6 — Gel du périmètre", "2027-01-17", "Reproductibilité vérifiée sur machine vierge"),
    ("M7 — Soutenance et rendu", "2027-01-25", "Tag v1.0, chacun présente n'importe quelle partie sans notes"),
]

LABELS = [
    ("epic", "6f42c1", "Épopée regroupant des user stories"),
    ("user-story", "0e8a16", "User story livrable"),
    ("task", "c2e0c6", "Tâche technique"),
    ("bug", "d73a4a", "Dysfonctionnement"),
    ("spike", "fbca04", "Exploration technique à durée limitée"),
    ("doc", "0075ca", "Documentation"),
    ("risk", "b60205", "Risque suivi avec plan B"),
    ("chore", "ededed", "Maintenance, outillage, organisation"),
    ("ingestion", "1d76db", "Lecture et compréhension des documents client"),
    ("search", "1d76db", "Recherche bibliographique et API"),
    ("rerank", "1d76db", "Brique ML de re-ranking"),
    ("generation", "1d76db", "Rédaction du rapport"),
    ("verification", "1d76db", "Vérification des citations"),
    ("eval", "1d76db", "Évaluation, métriques, protocole"),
    ("app", "1d76db", "Interface utilisateur"),
    ("infra", "1d76db", "Configuration, CLI, CI, cache"),
    ("data-annotation", "1d76db", "Jeu de données et annotation"),
    ("P0-bloquant", "b60205", "Sans cela le projet ne tient pas"),
    ("P1-important", "d93f0b", "Attendu pour un bon rendu"),
    ("P2-confort", "fef2c0", "Améliore sans être requis"),
    ("P3-bonus", "c5def5", "Démarque le projet si le temps le permet"),
    ("phase-0", "e4e669", "Phase 0-1 : cadrage"),
    ("phase-1", "e4e669", "Phase 0-1 : données et sources"),
    ("phase-2", "e4e669", "Phase 2 : pipeline E2E"),
    ("phase-3", "e4e669", "Phase 3 : brique ML"),
    ("phase-4", "e4e669", "Phase 4 : rédaction et vérification"),
    ("phase-5", "e4e669", "Phase 5 : évaluation"),
    ("phase-6", "e4e669", "Phase 6 : interface et doc"),
    ("phase-7", "e4e669", "Phase 7 : rendu et soutenance"),
    ("good-first-issue", "7057ff", "Bon point d'entrée"),
    ("needs-decision", "fbca04", "Attend une décision ou une information externe"),
    ("blocked", "000000", "Bloqué par autre chose"),
]

MILESTONE_BY_KEY = {m[0].split(" —")[0]: m[0] for m in MILESTONES}

# Stories dont le jalon n'est pas celui, par défaut, de leur épopée
MILESTONE_OVERRIDES = {
    "US-47": "M7",  # dates de soutenance : à confirmer jusqu'au bout
    "US-49": "M7",
    "US-50": "M7",
    "US-51": "M7",
}

KNOWN_LABELS = {name for name, _, _ in LABELS}

DOD = """
---
### Definition of Done
- [ ] Branche `feat/…` fusionnée dans `main` après relecture croisée
- [ ] Au moins un test, ou une justification écrite de son absence
- [ ] Docstrings et types sur les fonctions publiques
- [ ] `README.md` ou `docs/` mis à jour
- [ ] Aucune clé d'API ni donnée réelle commitée
- [ ] Critères d'acceptation cochés par le binôme de relecture
"""


def parse(md: str):
    issues = []

    # --- Épopées : "# EPIC n — Titre" suivi d'un bloc de métadonnées
    epic_re = re.compile(
        r"^# (EPIC (\d) — [^\n]+)\n\n(.*?)(?=\n---\n)", re.M | re.S
    )
    epics = []
    for m in epic_re.finditer(md):
        title, num, head = m.group(1), m.group(2), m.group(3)
        ms_match = re.search(r"\*\*Milestones?\*\* : ([^·\n]+)", head)
        ms_keys = re.findall(r"M\d", ms_match.group(1)) if ms_match else []
        milestone = MILESTONE_BY_KEY.get(ms_keys[0], "") if ms_keys else ""
        labels = ["epic", f"phase-{num}"]
        prio = re.search(r"\*\*Priorité\*\* : `([^`]+)`", head)
        if prio:
            labels.append(prio.group(1))
        epics.append(
            {
                "title": title,
                "body": head.strip() + "\n\n### Stories de cette épopée\n_À compléter avec les numéros d'issue après création._\n",
                "labels": labels,
                "milestone": milestone,
            }
        )

    # --- User stories : "### US-xx — Titre"
    story_re = re.compile(
        r"^### (US-\d\d) — ([^\n]+)\n([^\n]*)\n\n(.*?)(?=\n---\n)", re.M | re.S
    )
    # phase/milestone courants, hérités de l'épopée précédente
    for m in story_re.finditer(md):
        code, name, meta, body = m.groups()
        labels = ["user-story"] + [
            l for l in re.findall(r"`([^`]+)`", meta) if l in KNOWN_LABELS
        ]
        # phase et milestone depuis l'épopée qui précède la story
        head = md[: m.start()]
        phase = re.findall(r"\*\*Phase\*\* : `(phase-\d)`", head)
        if phase:
            labels.append(phase[-1])
        ms_keys = re.findall(r"\*\*Milestones?\*\* : ([^·\n]+)", head)
        milestone = ""
        if ms_keys:
            keys = re.findall(r"M\d", ms_keys[-1])
            if keys:
                milestone = MILESTONE_BY_KEY.get(keys[0], "")
        if code in MILESTONE_OVERRIDES:
            milestone = MILESTONE_BY_KEY[MILESTONE_OVERRIDES[code]]
        pts = re.search(r"\*\*(\d+) pts?\*\*", meta)
        est = f"\n**Estimation : {pts.group(1)} points**\n" if pts else ""
        issues.append(
            {
                "title": f"{code} — {name.strip()}",
                "body": body.strip() + "\n" + est + DOD,
                "labels": sorted(set(labels)),
                "milestone": milestone,
            }
        )

    # --- Risques : lignes du tableau RISK-xx
    risk_re = re.compile(
        r"^\| (RISK-\d\d) \| ([^|]+)\| ([^|]+)\| ([^|]+)\| ([^|]*)\|", re.M
    )
    for m in risk_re.finditer(md):
        code, risk, signal, planb, stories = (g.strip() for g in m.groups())
        body = (
            f"**Risque** : {risk}\n\n"
            f"**Signal d'alerte (déclencheur)** : {signal}\n\n"
            f"### Plan B\n- [ ] "
            + "\n- [ ] ".join(p.strip() for p in planb.split(","))
            + f"\n\n**Stories liées** : {stories or '—'}\n\n"
            "### Suivi\n- [ ] Signal d'alerte surveillé (qui, à quelle fréquence)\n"
            "- [ ] Plan B déclenché, ou risque écarté à la clôture\n"
        )
        issues.append(
            {
                "title": f"{code} — {risk}",
                "body": body,
                "labels": ["risk"],
                "milestone": "",
            }
        )

    return epics + issues


def main() -> int:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "BACKLOG.md")
    md = src.read_text(encoding="utf-8")
    issues = parse(md)
    out = {
        "labels": [
            {"name": n, "color": c, "description": d} for n, c, d in LABELS
        ],
        "milestones": [
            {"title": t, "due_on": d, "description": desc}
            for t, d, desc in MILESTONES
        ],
        "issues": issues,
    }
    Path("issues.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    epics = sum(1 for i in issues if "epic" in i["labels"])
    stories = sum(1 for i in issues if "user-story" in i["labels"])
    risks = sum(1 for i in issues if "risk" in i["labels"])
    print(
        f"issues.json écrit : {len(issues)} issues "
        f"({epics} épopées, {stories} stories, {risks} risques), "
        f"{len(LABELS)} labels, {len(MILESTONES)} milestones."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
