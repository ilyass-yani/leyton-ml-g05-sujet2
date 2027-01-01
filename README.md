# Sujet 2 — Rapports techniques justificatifs

Prototype étudiant pour préparer, à partir de dossiers fictifs, un brouillon de rapport technique sourcé et traçable. Il aide à organiser les éléments du dossier, rechercher des publications et produire un rapport à vérifier. Il ne décide pas de l'éligibilité au CIR/CII et ne remplace ni expertise scientifique ni conseil fiscal.

[![CI](https://github.com/ilyass-yani/leyton-ml-g05-sujet2/actions/workflows/ci.yml/badge.svg)](https://github.com/ilyass-yani/leyton-ml-g05-sujet2/actions/workflows/ci.yml)

## Phase 0-1 — Cadrage, organisation et données

- [x] Note de cadrage, glossaire, architecture de bout en bout et fonctionnement d'équipe proposés.
- [x] Trois dossiers fictifs de développement, chacun avec quatre documents (D1 en Word et PDF, D2 et D3 en Markdown/TXT).
- [x] Adaptateurs de recherche OpenAlex, Semantic Scholar, arXiv et HAL; Crossref pour vérifier les DOI; formats normalisés et cache.
- [x] Comparatif documentaire initial des bases et tests hors ligne.
- [ ] Inscription du groupe au Google Sheet, invitation de l'encadrant et répartition réelle des rôles.
- [ ] Relecture collective et validation métier des dossiers.
- [ ] Le dossier `holdout` a déjà été ouvert pour sa rédaction : il ne constitue pas un jeu scellé.
- [ ] Confirmer depuis le réseau de l'équipe l'accès Semantic Scholar avec une clé configurée (voir `docs/sources.md`).

## Phase 2 — Pipeline simple de bout en bout

- [x] Ingestion de TXT/Markdown, DOCX et PDF; nettoyage, passages, pages et offsets; export JSON.
- [x] Profil projet local déterministe avec preuves liées aux passages.
- [x] Génération de requêtes françaises et anglaises avec provenance par verrou; collecte et dédoublonnage en JSONL.
- [x] Baseline BM25 reproductible, rapport Markdown/DOCX et bibliographie construite par le code depuis les métadonnées des bases.
- [x] CLI reproductible, cache, journaux de durée, tests hors réseau et CI.
- [x] Exécutions réseau vérifiées sur les trois dossiers : 200 candidats uniques pour D1, 207 pour D2 et 179 pour D3 (10 requêtes par dossier, sans erreur signalée). Les résultats et rapports générés restent locaux et sont exclus de Git; le nombre de candidats varie selon les API.

## Installation et exécution

Python 3.11+. Installer les dépendances dans un environnement virtuel, lancer les tests, puis le pipeline :

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\python -m src.run --dossier d1
```

Application web (FastAPI + Jinja2 + HTMX), à ouvrir sur http://127.0.0.1:8000 :

```powershell
Copy-Item .env.example .env   # la première fois; les clés sont facultatives
.venv\Scripts\python -m uvicorn src.app.main:app --reload --env-file .env
```

À l'envoi du dossier, des règles cherchent dans les documents l'objectif, la date de début, les verrous et les mots-clés français; le consultant complète et corrige. Pour qu'un LLM choisisse l'objectif, les verrous et les mots-clés, et propose les mots-clés anglais, remplir `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` et écrire `LLM_READ_DOCUMENTS=oui` dans `.env`. **Les documents partent alors en entier vers ce modèle** : avec une API extérieure, seulement pour des dossiers fictifs. Détails : [docs/choix_techniques.md](docs/choix_techniques.md).

Quand le consultant valide un profil complet, l'application lance la recherche multi-bases et affiche les notices et les erreurs éventuelles. Si elle trouve moins de 10 sources pertinentes, elle élargit la recherche, deux fois au plus. Les filtres d'antériorité et les contrôles DOI indiquent aussi les sources écartées. EPO OPS ajoute les brevets lorsque les variables `EPO_OPS_KEY` et `EPO_OPS_SECRET` sont configurées.

La vue consultant (http://127.0.0.1:8000/consultant) liste les dossiers envoyés par les clients. Un clic ouvre le brouillon s'il existe, sinon le profil. États possibles :

- **Analyse en cours** : les documents du client sont en train d'être lus.
- **Analyse en retard** : toujours pas de résultat après 2 minutes; le consultant peut la relancer depuis le dossier.
- **Analyse échouée** : le consultant peut la relancer depuis le dossier.
- **Profil à vérifier** : le profil attend la correction et la validation du consultant.
- **Recherche non terminée** : la recherche est en cours, ou elle s'est arrêtée; dans ce second cas, rouvrir puis revalider le profil.
- **Brouillon prêt à relire** : le brouillon CIR est généré.
- **Rapport validé** : le consultant a validé le rapport; le modifier le remet en brouillon.
- **Profil validé** : ancien dossier, recherché avant l'ajout du brouillon.

La colonne « Remarques » signale les erreurs pendant la recherche et l'absence de source retenue.

Recherche seule :

```powershell
.venv\Scripts\python -m src.search "détection de défauts par vision industrielle" --provider openalex
```

### Pipeline en ligne de commande

Le CLI accepte `d1`, `d2` ou `d3`. Il recherche des sources en ligne et produit par défaut :

- `data/processed/<dossier>.json` et `<dossier>-profile.json`
- `data/candidates/<dossier>.jsonl`
- `reports/generated/<dossier>.md`, `.docx` et `-audit.json`

Ces sorties et le cache sont exclus de Git. Les APIs publiques peuvent être indisponibles ou limiter les requêtes; les erreurs restent visibles dans les journaux. Par défaut, les quatre bases de recherche sont interrogées en parallèle; `--provider` change l'ordre dans lequel les métadonnées de doublons sont fusionnées.

Options principales :

```powershell
.venv\Scripts\python -m src.run --dossier d2 --provider crossref --reranker bm25 --out reports/generated/d2.md
.venv\Scripts\python -m src.run --dossier d3 --no-cache
.venv\Scripts\python -m src.run --dossier d1 --reranker bge   # modèle à installer : docs/reranker.md
```

Le client utilise les APIs publiques sans clé lorsque le fournisseur le permet. `OPENALEX_API_KEY`, `SEMANTIC_SCHOLAR_API_KEY` et `CROSSREF_MAILTO` sont facultatives; EPO OPS requiert `EPO_OPS_KEY` et `EPO_OPS_SECRET`. Voir [.env.example](.env.example). L'application web lit `.env` grâce à `--env-file`; la ligne de commande ne le lit pas : exportez les variables dans le terminal. Ne placez jamais de vraie clé dans `.env.example` ou le dépôt.

Les tests utilisent des fournisseurs simulés, sans réseau ni clé. La CI lance `ruff check .` et les tests sous Python 3.11 et 3.14 à chaque PR.

## Structure utile

**Avant de contribuer** : lire `CONTRIBUTING.md` (processus « Avancer une carte ») et `docs/avancement.md`
(état des cartes). Plan de travail et backlog : `docs/plan/`.

- `docs/cadrage.md`, `docs/glossaire.md`, `docs/architecture.md`
- `docs/sources.md`, `docs/requetes-recherche.md`, `docs/reranker.md`, `docs/alerte.md`, `docs/choix_techniques.md`, `docs/organisation.md`
- `data/dossiers/dev/` : dossiers fictifs de développement
- `data/dossiers/holdout/` : brouillon déjà consulté, pas un vrai jeu scellé
- `src/models.py`, `src/schema.sql` : types partagés et tables de la base
- `src/graph.py` : étapes d'un dossier dans l'application (LangGraph)
- `src/ingestion/`, `src/search/`, `src/generation/`, `src/run.py` : pipeline
- `src/training/` : données et fine-tuning du reranker, sur une machine avec GPU (`requirements-ml.txt`)
- `src/llm.py` : appel au LLM facultatif (API ou modèle local)
- `src/verification/` : alerte sur les phrases reformulées, son entraînement et sa mesure
- `src/app/` : application web; `src/evaluation/` : mesures (Recall@k, nDCG@k, bootstrap)
- `tests/` : tests unitaires hors ligne et tests E2E à fournisseurs simulés

Le README racine décrit le projet et son lancement; [data/README.md](data/README.md) décrit spécifiquement les scénarios. Ils sont complémentaires, pas des doublons.

## Brouillon CIR 2025

Une fois le profil validé et la recherche terminée, le brouillon a sa propre page
(`/consultant/<dossier>/brouillon`), ouverte depuis la liste des dossiers ou depuis le profil.
Le rapport est à gauche. Un clic sur une phrase, ou Entrée au clavier, affiche sa source à droite :

- **document du client** : nom du document, page (PDF) ou section (Word), passage avec la phrase surlignée;
- **publication** : auteurs, année, DOI et passage exact du résumé, ou le titre s'il n'y a pas de résumé;
- **brevet** : numéro, année, lien Espacenet et passage exact.

Une phrase dont le passage n'existe pas est marquée « Source introuvable ».
Les exports Markdown (ligne de commande) et Word (ligne de commande et vue consultant) suivent la [même trame](docs/trame_cir.md).
Les extraits des documents Word du client ne sont pas encore cités, faute de numéro de page.
Les cases sans preuve paginée du client ou sans source retenue restent à compléter.

### Reformuler l'état de l'art en français

Si un LLM est configuré (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` dans `.env`), la page propose **Reformuler l'état de
l'art en français**. Chaque extrait de publication ou de brevet est remplacé par une phrase française, marquée
« reformulé par » avec le nom du modèle, qui garde la même source. Une phrase qui ne passe pas les contrôles laisse
l'extrait d'origine. Aucun texte du client n'est envoyé. Le modèle de l'[alerte](docs/alerte.md) doit être installé.
La version d'avant reste dans l'historique. Détails : [docs/choix_techniques.md](docs/choix_techniques.md).

### Modifier puis valider le rapport

Dans cette page, le consultant modifie ou retire la phrase choisie, et complète les cases vides. Une phrase
modifiée garde sa source et est marquée « modifié par le consultant »; un texte ajouté est marqué « saisi par le
consultant », sans source. Les exports ne les présentent jamais comme des citations.

Le dossier attend ensuite un clic sur **Valider le rapport** : rien d'autre ne le marque « validé ». Modifier un
rapport validé le remet en brouillon. Si le rapport a changé depuis l'ouverture de la page, l'enregistrement et la
validation sont refusés, et le texte saisi est réaffiché.

### Historique des versions

La page `/consultant/<dossier>/historique`, ouverte depuis le brouillon ou le profil, liste les versions datées du
rapport : brouillon généré, correction, validation, restauration. Chacune s'affiche en entier, avec ce qui a changé
depuis la précédente. **Restaurer** crée une nouvelle version, à valider, avec le profil et les sources de l'époque;
rien n'est effacé.

### Exporter en Word

Le lien **Exporter en Word** de la page du brouillon télécharge le rapport actuel, avec ses corrections : un titre par
rubrique et par case, puis la bibliographie des sources retenues (auteurs, année, titre, DOI ou numéro de brevet).
Tant que le rapport n'est pas validé, le fichier porte la mention « brouillon » dans son nom, en haut de chaque page
et sous le titre.

## Points de différence possibles

La page `/consultant/<dossier>/differences`, ouverte depuis le brouillon ou le profil, compare les mots-clés
français tirés des documents du client aux titres et résumés des sources retenues :

- **point de différence possible** : notion absente en français et en anglais;
- **non vérifiable** : notion absente, mais sans équivalent anglais saisi par le consultant;
- **déjà présente** : notion trouvée dans au moins une source retenue.

Le consultant saisit les équivalents anglais, puis confirme ou rejette chaque point. Son choix est gardé dans la
base. Si le profil est rouvert, un rejet reste et une confirmation est à refaire. Un point confirmé n'entre pas dans
le rapport : le consultant rédige la comparaison. L'outil cherche les mots exacts, donc une source peut dire la même
chose autrement; il signale aussi les notions présentes dans des sources trouvées mais non retenues.

## Alerte sur une phrase reformulée

Dans la page du brouillon, le consultant peut essayer une reformulation de la phrase choisie, ou l'enregistrer.
L'outil la compare au passage d'origine et affiche le résultat sous la phrase :

- **Alerte** : le passage ne semble pas soutenir la reformulation;
- **Aucune alerte** : à relire quand même, l'outil peut se tromper;
- **Vérification non faite** : le modèle n'est pas installé, est en panne, ou le texte est trop long.

« Comparer au passage » n'enregistre rien. Le modèle tourne sur CPU et reste hors de Git :
installation, mesures et licences dans [docs/alerte.md](docs/alerte.md). Sur 48 phrases françaises, environ 8 alertes
sur 10 sont justifiées et 7 erreurs sur 10 sont signalées; ce petit jeu reste à relire par un membre.

## Limites Phase 2

Le pipeline produit un brouillon reproductible et expose les sources candidates. La pertinence scientifique doit encore être évaluée humainement; BM25 n'est pas une preuve de pertinence. L'évaluation ML du classement, le rapport manuel de comparaison et le scellement d'un nouveau jeu de test sont prévus dans les phases suivantes.
