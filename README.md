# Sujet 2 — Rapports techniques justificatifs

Prototype étudiant pour préparer, à partir de dossiers fictifs, un brouillon de rapport technique sourcé et traçable. Il aide à organiser les éléments du dossier, rechercher des publications et produire un rapport à vérifier. Il ne décide pas de l'éligibilité au CIR/CII et ne remplace ni expertise scientifique ni conseil fiscal.

[![CI](https://github.com/ilyass-yani/leyton-ml-g05-sujet2/actions/workflows/ci.yml/badge.svg)](https://github.com/ilyass-yani/leyton-ml-g05-sujet2/actions/workflows/ci.yml)

## Phase 0-1 — Cadrage, organisation et données

- [x] Note de cadrage, glossaire, architecture de bout en bout et fonctionnement d'équipe proposés.
- [x] Trois dossiers fictifs de développement, chacun avec quatre documents Markdown/TXT.
- [x] Adaptateurs de recherche OpenAlex, Crossref, Semantic Scholar et arXiv; format commun, cache, retries, repli et dédoublonnage.
- [x] Comparatif documentaire initial des bases et tests hors ligne.
- [ ] Inscription du groupe au Google Sheet, invitation de l'encadrant et répartition réelle des rôles.
- [ ] Relecture collective et validation métier des dossiers.
- [ ] Le dossier `holdout` a déjà été ouvert pour sa rédaction : il ne constitue pas un jeu scellé.
- [ ] Confirmer depuis le réseau de l'équipe l'accès Crossref, Semantic Scholar et arXiv (voir `docs/sources.md`).

## Phase 2 — Pipeline simple de bout en bout

- [x] Ingestion de TXT/Markdown, DOCX et PDF; nettoyage, passages, pages et offsets; export JSON.
- [x] Profil projet local déterministe avec preuves liées aux passages; extracteur LLM optionnel validé par Pydantic.
- [x] Génération de requêtes françaises et anglaises avec provenance par verrou; collecte et dédoublonnage en JSONL.
- [x] Baseline BM25 reproductible, rapport Markdown/DOCX et bibliographie construite par le code depuis les métadonnées des bases.
- [x] CLI reproductible, cache, journaux de durée/appels/coût LLM, tests hors réseau et CI.
- [x] Exécutions réseau vérifiées sur les trois dossiers : 200 candidats uniques pour D1, 207 pour D2 et 179 pour D3 (10 requêtes par dossier, sans erreur signalée). Les résultats et rapports générés restent locaux et sont exclus de Git; le nombre de candidats varie selon les API.
- [ ] Configurer un fournisseur LLM si l'équipe veut tester les modes `--extractor llm` et `--writer llm`; aucune clé ni aucun appel facturé n'est requis pour les tests locaux.

## Installation et exécution

Python 3.10+ :

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m src.run --dossier d1
```

Le CLI accepte `d1`, `d2` ou `d3`. Il recherche des sources en ligne et produit par défaut :

- `data/processed/<dossier>.json` et `<dossier>-profile.json`
- `data/candidates/<dossier>.jsonl`
- `reports/generated/<dossier>.md`, `.docx` et `-audit.json`

Ces sorties et le cache sont exclus de Git. Les APIs publiques peuvent être indisponibles ou limiter les requêtes; les erreurs restent visibles dans les journaux. Pour choisir une autre source primaire, modifier `--provider`; les autres fournisseurs servent de repli.

Options principales :

```powershell
python -m src.run --dossier d2 --provider crossref --reranker bm25 --out reports/generated/d2.md
python -m src.run --dossier d1 --extractor llm --writer llm
python -m src.run --dossier d3 --no-cache
```

Les modes LLM sont optionnels et utilisent une API compatible OpenAI. Copier les variables pertinentes de [.env.example](.env.example) dans l'environnement du processus; le programme ne charge pas automatiquement un fichier `.env`. Ne transmettez que des documents fictifs ou explicitement autorisés. Le coût estimé n'est affiché que si les deux tarifs par million de tokens sont configurés.

Les tests utilisent des fournisseurs simulés, sans réseau ni clé. Pour lint et tests : `python -m pip install -r requirements-dev.txt`, puis `ruff check .` et `python -m unittest discover -s tests -v`.

## Structure utile

- `docs/cadrage.md`, `docs/glossaire.md`, `docs/architecture.md`
- `docs/sources.md`, `docs/choix_techniques.md`, `docs/organisation.md`
- `data/dossiers/dev/` : dossiers fictifs de développement
- `data/dossiers/holdout/` : brouillon déjà consulté, pas un vrai jeu scellé
- `src/ingestion/`, `src/search/`, `src/generation/`, `src/run.py`
- `tests/` : tests unitaires hors ligne et tests E2E à fournisseurs simulés

Le README racine décrit le projet et son lancement; [data/README.md](data/README.md) décrit spécifiquement les scénarios. Ils sont complémentaires, pas des doublons.

## Limites Phase 2

Le pipeline produit un brouillon reproductible et expose les sources candidates. La pertinence scientifique doit encore être évaluée humainement; BM25 n'est pas une preuve de pertinence. Le vérificateur de citations, l'évaluation ML, le rapport manuel de comparaison et le scellement d'un nouveau jeu de test sont prévus dans les phases suivantes.
