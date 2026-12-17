"""Réécrit le corps des issues depuis issues.json, sans BOM.

Utile si les issues ont été créées par une version du script PowerShell qui
écrivait les fichiers de corps en UTF-8 avec BOM : le BOM en tête casse le
rendu du bloc de citation « > En tant que… ».

Usage :
    python fix_issue_bodies.py <owner/repo> [--dry-run]

L'appariement se fait par titre exact, pas par numéro d'issue.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def gh(args: list[str]) -> str:
    out = subprocess.run(
        ["gh", *args], capture_output=True, text=True, encoding="utf-8"
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip())
    return out.stdout


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    repo = sys.argv[1]
    dry = "--dry-run" in sys.argv

    wanted = {
        i["title"]: i["body"]
        for i in json.loads(Path("issues.json").read_text(encoding="utf-8"))["issues"]
    }
    live = json.loads(
        gh(["issue", "list", "--repo", repo, "--limit", "300",
            "--state", "all", "--json", "number,title,body"])
    )

    fixed = skipped = missing = 0
    for issue in live:
        body = wanted.get(issue["title"])
        if body is None:
            missing += 1
            print(f"  ?    #{issue['number']} {issue['title']} (absent d'issues.json)")
            continue
        if issue["body"].lstrip("﻿") == issue["body"] and issue["body"] == body:
            skipped += 1
            continue
        if dry:
            print(f"  [dry] #{issue['number']} {issue['title']}")
            fixed += 1
            continue
        with tempfile.NamedTemporaryFile(
            "w", suffix=".md", delete=False, encoding="utf-8", newline="\n"
        ) as fh:
            fh.write(body)          # pas de BOM : encoding='utf-8', non 'utf-8-sig'
            tmp = fh.name
        try:
            gh(["issue", "edit", str(issue["number"]), "--repo", repo,
                "--body-file", tmp])
            print(f"  ok   #{issue['number']} {issue['title']}")
            fixed += 1
        except RuntimeError as exc:
            print(f"  ECHEC #{issue['number']} {issue['title']} : {exc}")
        finally:
            Path(tmp).unlink(missing_ok=True)

    print(f"\n{fixed} corrigées, {skipped} déjà correctes, {missing} non appariées.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
