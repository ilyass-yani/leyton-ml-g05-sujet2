"""Crée dans un dépôt les issues US-19 → US-51 et RISK-01 → RISK-10 d'issues.json.

Pensé pour un dépôt où l'on n'a que les droits de lecture : sur un dépôt public,
ouvrir une issue reste possible, mais poser un label ou un jalon demande les
droits d'écriture. Les métadonnées (phase, priorité, estimation, jalon suggéré)
sont donc écrites en tête du corps de l'issue, et le jalon reste à poser à la
main par un membre du dépôt.

Usage :
    python post_missing_issues.py <owner/repo> [--dry-run]

Les titres déjà présents dans le dépôt sont ignorés : le script peut être
relancé sans créer de doublon.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Stories à publier : phases 3 à 7. Les phases 0 à 2 sont déjà couvertes
# par les issues existantes du dépôt.
FIRST_STORY = 19
LAST_STORY = 51

# Jalons de CE dépôt (titres tels qu'ils y existent), par phase du backlog.
MILESTONE_BY_PHASE = {
    "phase-3": "M2 – Brique ML",
    "phase-4": "M3 – Rédaction et vérification",
    "phase-5": "M4 – Évaluation",
    "phase-6": "M5 – Interface et documentation",
    "phase-7": "M6 – Rendu et soutenance",
}


def gh(args: list[str]) -> str:
    out = subprocess.run(
        ["gh", *args], capture_output=True, text=True, encoding="utf-8"
    )
    if out.returncode != 0:
        raise RuntimeError((out.stderr or out.stdout).strip().splitlines()[0])
    return out.stdout


def selected(issues: list[dict]) -> list[dict]:
    keep = []
    for i in issues:
        m = re.match(r"US-(\d\d)", i["title"])
        if m and FIRST_STORY <= int(m.group(1)) <= LAST_STORY:
            keep.append(i)
        elif i["title"].startswith("RISK-"):
            keep.append(i)
    return keep


def header(issue: dict) -> str:
    labels = issue["labels"]
    phase = next((l for l in labels if l.startswith("phase-")), None)
    prio = next((l for l in labels if l.startswith("P")), None)
    comps = [
        l
        for l in labels
        if l not in {"user-story", "risk", "epic", phase, prio}
    ]
    bits = []
    if prio:
        bits.append(f"**Priorité** : `{prio}`")
    if comps:
        bits.append("**Composant** : " + ", ".join(f"`{c}`" for c in comps))
    if phase:
        bits.append(f"**Phase** : `{phase}`")
    ms = MILESTONE_BY_PHASE.get(phase or "")
    if ms:
        bits.append(f"**Jalon à poser** : {ms}")
    bits.append("_Référence : `docs/BACKLOG.md`_")
    return " · ".join(bits) + "\n\n"


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    repo = sys.argv[1]
    dry = "--dry-run" in sys.argv

    data = json.loads(Path("issues.json").read_text(encoding="utf-8"))
    todo = selected(data["issues"])

    existing = {
        i["title"]
        for i in json.loads(
            gh(["issue", "list", "--repo", repo, "--state", "all",
                "--limit", "300", "--json", "title"])
        )
    }

    created = skipped = failed = 0
    for n, issue in enumerate(todo, 1):
        if issue["title"] in existing:
            print(f"  = {n:2}/{len(todo)} deja presente : {issue['title']}")
            skipped += 1
            continue
        body = header(issue) + issue["body"]
        if dry:
            print(f"  [dry] {n:2}/{len(todo)} {issue['title']}")
            created += 1
            continue
        with tempfile.NamedTemporaryFile(
            "w", suffix=".md", delete=False, encoding="utf-8", newline="\n"
        ) as fh:
            fh.write(body)
            tmp = fh.name
        try:
            url = gh(["issue", "create", "--repo", repo,
                      "--title", issue["title"], "--body-file", tmp]).strip()
            print(f"  ok {n:2}/{len(todo)} {url}")
            created += 1
        except RuntimeError as exc:
            print(f"  ECHEC {issue['title']} : {exc}")
            failed += 1
        finally:
            Path(tmp).unlink(missing_ok=True)
            time.sleep(0.7)   # limite de debit de l'API

    print(f"\n{created} creees, {skipped} deja presentes, {failed} en echec.")
    if not dry and created:
        print("Un membre du depot doit encore poser labels et jalons "
              "(droits d'ecriture requis).")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
