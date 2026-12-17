# Sujet 2 — Rapports techniques justificatifs

Prototype de recherche pour produire un rapport technique documenté à partir d'un dossier projet fictif. Le système doit rendre chaque source vérifiable, aider à retrouver les travaux pertinents et permettre, à terme, de comparer le rapport généré à un rapport rédigé manuellement.

Le projet ne décide pas de l'éligibilité d'un projet au CIR/CII et ne remplace ni une expertise scientifique, ni un conseil fiscal.

## Phase 0-1 — Socle du projet

- [x] Reformulation du besoin et architecture initiale dans `docs/`.
- [x] Trois dossiers fictifs de développement; un brouillon distinct de dossier de test.
- [x] Adaptateurs à format commun pour OpenAlex, Crossref, Semantic Scholar et arXiv.
- [x] Interface de recherche unifiée avec cache disque, dédoublonnage et repli.
- [x] Tests unitaires hors ligne des adaptateurs et de l'interface unifiée.
- [ ] Le dossier de test est dans le dépôt et a déjà été ouvert pour sa rédaction : il n'est **pas scellé**. Le remplacer/geler après la Phase 2 avant toute évaluation finale.
- [ ] Validation humaine des dossiers, mélange de formats PDF/DOCX/TXT et relecture croisée.
- [ ] Comparatif des API à relire/valider par le groupe; l'accès réseau à trois fournisseurs reste à confirmer.
- [ ] Inscription du groupe au Google Sheet et invitation de l'encadrant (action externe à réaliser par le groupe).
- [ ] Attribution des rôles et validation collective du cadrage et des données.

Vérification réseau initiale (28 novembre 2026) : OpenAlex a répondu; Crossref a expiré pendant la négociation TLS, Semantic Scholar a répondu HTTP 429 et arXiv a échoué la vérification du certificat TLS. Les erreurs sont remontées sans désactiver la validation TLS. Réessayer depuis le réseau de l'équipe et respecter les quotas, en particulier le délai arXiv.

## Démarrage

Python 3.10+. La recherche n'utilise que la bibliothèque standard. Depuis la racine du dépôt :

```powershell
python -m unittest discover -s tests -v
python -m src.search "détection de défauts par vision industrielle" --provider openalex
```

Application web (FastAPI + Jinja2 + HTMX) et ses tests : installer les dépendances dans un environnement
virtuel, puis lancer le serveur et ouvrir http://127.0.0.1:8000 :

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\python -m uvicorn src.app.main:app --reload
```

Le client utilise les APIs publiques sans clé par défaut lorsque le fournisseur le permet. `OPENALEX_API_KEY` et `SEMANTIC_SCHOLAR_API_KEY` sont facultatives dans l'environnement du processus; voir [.env.example](.env.example). Le fichier `.env` n'est pas chargé automatiquement par Python : exportez les variables dans le terminal ou configurez votre environnement. Ne placez jamais de vraie clé dans `.env.example` ou le dépôt.

Les appels en ligne dépendent de la disponibilité et des quotas des fournisseurs. Les tests unitaires utilisent des réponses simulées et ne prétendent pas valider l'accès réseau de votre environnement.

## Organisation

**Avant de contribuer** : lire `CONTRIBUTING.md` (processus « Avancer une carte ») et `docs/avancement.md`
(état des cartes). Plan de travail et backlog : `docs/plan/`.

- `docs/cadrage.md` : besoin, périmètre et critères métier.
- `docs/architecture.md` : parcours cible, composants et points de contrôle.
- `docs/sources.md` : comparaison initiale des services bibliographiques et limites d'accès.
- `docs/glossaire.md` : vocabulaire métier proposé.
- `docs/organisation.md` : décisions d'équipe et actions à confirmer.
- `docs/journal.md` : modèle de compte-rendu; aucun rituel d'équipe n'est inventé.
- `docs/usage_ia.md` : provenance des contenus générés et vérifications à effectuer.
- `data/dossiers/dev/` : dossiers fictifs de développement.
- `data/dossiers/holdout/` : dossier de test réservé; ne pas l'utiliser pour concevoir ou régler le système.
- `src/search/` : clients de recherche et modèle de résultat normalisé.
- `tests/` : tests unitaires hors ligne.

Le README racine présente le projet et son exécution; [data/README.md](data/README.md) décrit spécifiquement les dossiers d'essai : ils ne sont pas des doublons. Les exemples sont synthétiques, créés avec l'aide d'une IA, et doivent être relus par le groupe avant utilisation.

## État du prototype

Ce dépôt couvre le cadrage initial et une base de recherche testable hors ligne. Il ne valide pas à lui seul tous les critères du backlog Phase 0-1 : les actions d'équipe, la relecture métier, les conditions d'accès réelles aux fournisseurs et le scellement futur du dossier de test restent ouverts. Le pipeline de rédaction, le re-ranking appris, la vérification des citations et la comparaison avec un rapport manuel restent à construire dans les phases suivantes.
