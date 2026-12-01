# Backlog produit — Sujet 2 : Rapports techniques justificatifs (CIR/CII)

> Dépôt cible : `leyton-ml-g05-sujet2`
> Période : **28 novembre 2026 → 25 janvier 2027** (rendu + tag `v1.0`)
> Source : *Feuille de route – Sujet 2*

Ce document est le backlog complet du projet : **8 épopées**, **51 user stories**, chacune avec ses critères d'acceptation et ses tâches techniques. Il est prêt à être découpé en issues GitHub (voir [Mise en place sur GitHub](#mise-en-place-sur-github) en fin de document).

---

## Correspondance avec les issues du dépôt

Au 1er décembre 2026, le backlog est ouvert comme suit dans l'onglet Issues :

| Contenu | Issues |
|---|---|
| Phases 0 à 2 (cadrage, données, pipeline de base) | #1 – #13, rédigées par `Bass1226` sous la forme « En tant que… » |
| Brique ML — US-19 → US-30 | #14 – #25 |
| Rédaction et vérification — US-31 → US-37 | #26 – #32 |
| Évaluation et comparaison — US-38 → US-42 | #33 – #37 |
| Interface, démo, documentation — US-43 → US-47 | #38 – #42 |
| Rendu et soutenance — US-48 → US-51 | #43 – #46 |
| Risques — RISK-01 → RISK-10 | #47 – #56 |

Les issues #14 à #56 ont été ouvertes sans label ni jalon (droits d'écriture
requis) : la priorité, le composant et le **jalon à poser** figurent en première
ligne de chaque corps d'issue, et restent à affecter depuis la liste des issues.

Les stories US-01 à US-18 de ce document recoupent les issues #1 à #13. Ce
document garde la numérotation complète pour rester lisible seul ; en cas
d'écart, **les issues du dépôt font foi**.


---

## Table des matières

- [Correspondance avec les issues du dépôt](#correspondance-avec-les-issues-du-dépôt)
- [Conventions](#conventions)
- [Jalons (milestones)](#jalons-milestones)
- [Labels](#labels)
- [Rôles](#rôles)
- [EPIC 0 — Organisation, cadrage et dépôt](#epic-0--organisation-cadrage-et-dépôt)
- [EPIC 1 — Données et sources de recherche](#epic-1--données-et-sources-de-recherche)
- [EPIC 2 — Pipeline de bout en bout (v0 simple)](#epic-2--pipeline-de-bout-en-bout-v0-simple)
- [EPIC 3 — Brique ML : re-ranking des sources](#epic-3--brique-ml--re-ranking-des-sources)
- [EPIC 4 — Rédaction sourcée et vérification des citations](#epic-4--rédaction-sourcée-et-vérification-des-citations)
- [EPIC 5 — Évaluation et comparaison au rapport manuel](#epic-5--évaluation-et-comparaison-au-rapport-manuel)
- [EPIC 6 — Interface, démo, documentation et qualité du dépôt](#epic-6--interface-démo-documentation-et-qualité-du-dépôt)
- [EPIC 7 — Rendu final et soutenance](#epic-7--rendu-final-et-soutenance)
- [Matrice de traçabilité](#matrice-de-traçabilité-exigences--stories)
- [Risques suivis comme issues](#risques-suivis-comme-issues)
- [Checklist finale de rendu](#checklist-finale-de-rendu)
- [Mise en place sur GitHub](#mise-en-place-sur-github)

---

## Conventions

**Format des user stories**

```
US-XX — Titre
En tant que <rôle>, je veux <capacité> afin de <bénéfice>.
Critères d'acceptation : liste vérifiable (Given/When/Then implicite)
Tâches : découpage technique, 1 commit minimum par tâche
```

**Personas**

| Persona | Description |
|---|---|
| **Consultant Leyton** | utilisateur final : part d'un dossier client, veut un brouillon de rapport fiable et traçable |
| **Client (entreprise)** | fournit les documents internes, subit le contrôle fiscal |
| **Membre de l'équipe** | développe, annote, évalue |
| **Jury / encadrant** | évalue le dépôt, la démo, la défense des choix |
| **Vérificateur fiscal** | lecteur final du rapport, exige un état de l'art contrôlable |

**Estimation** : points de story (1, 2, 3, 5, 8, 13) en suite de Fibonacci. 1 point ≈ 2 h de travail d'une personne.

**Definition of Done (globale, applicable à toute story)**

- [ ] Code sur une branche `feat/…` fusionnée dans `main` après relecture croisée
- [ ] Au moins un test (unitaire ou de format de sortie) ou une justification écrite de son absence
- [ ] Docstrings + types sur les fonctions publiques
- [ ] Documentation mise à jour (`README.md` ou `docs/`)
- [ ] Aucune clé d'API ni donnée réelle commitée
- [ ] Critères d'acceptation de la story cochés par le binôme de relecture

---

## Jalons (milestones)

| # | Milestone | Fenêtre | Critère de sortie |
|---|---|---|---|
| M0 | Cadrage et données | 28 nov – 6 déc | Un membre extérieur comprend le projet en lisant le README |
| M1 | Pipeline E2E v0 | 7 – 20 déc | Les 3 dossiers de dev donnent un rapport sans intervention manuelle |
| M2 | Brique ML évaluée | 14 déc – 3 jan | Le cross-encoder (ou l'hybride) bat BM25 de façon mesurable, ou l'échec est documenté |
| M3 | Rédaction sourcée vérifiée | 28 déc – 10 jan | 0 référence inexistante, < 5 % d'affirmations non soutenues |
| M4 | Évaluation et comparaison | 4 – 14 jan | Chaque affirmation de la soutenance est adossée à un chiffre |
| M5 | Interface et documentation | 21 déc – 18 jan | Une personne extérieure lance l'app en < 10 min depuis le README |
| M6 | Gel du périmètre | 11 – 17 jan | Reproductibilité vérifiée sur machine vierge |
| M7 | Soutenance et rendu | 18 – 25 jan | Tag `v1.0`, chacun présente n'importe quelle partie sans notes |

> ⚠️ Les dates exactes de la **revue de mi-parcours** et de la **soutenance** sont communiquées en séance. Créer l'issue `US-46` pour les inscrire dès qu'elles sont connues.

---

## Labels

**Type** : `epic` · `user-story` · `task` · `bug` · `spike` · `doc` · `risk` · `chore`
**Composant** : `ingestion` · `search` · `rerank` · `generation` · `verification` · `eval` · `app` · `infra` · `data-annotation`
**Priorité** : `P0-bloquant` · `P1-important` · `P2-confort` · `P3-bonus`
**Phase** : `phase-0` → `phase-7`
**Autres** : `good-first-issue` · `needs-decision` · `blocked`

---

## Rôles

| Rôle | Responsabilités | Binôme de relecture |
|---|---|---|
| **Coordination et rendu** | planning, dépôt, README, démo, liaison encadrant / Leyton | ML |
| **Ingestion et compréhension** | extraction de texte, fiche projet, génération de requêtes | Recherche |
| **Recherche et sources** | clients d'API, dédoublonnage, cache, qualité des métadonnées | Ingestion |
| **ML et évaluation** | annotation, entraînement, ablation, métriques, protocole | Coordination |
| **Rédaction et vérification** | rédaction contrainte, NLI, audit, export, interface | ML |

À 3 ou 4 personnes : regrouper *Coordination + Rédaction*, puis *Ingestion + Recherche*.

---

# EPIC 0 — Organisation, cadrage et dépôt

**Objectif** : à la fin de la première semaine, le dépôt existe, le besoin métier est reformulé, l'architecture est dessinée.
**Milestone** : M0 · **Phase** : `phase-0` · **Priorité** : `P0-bloquant`

---

### US-01 — Création du dépôt et de sa structure
`P0-bloquant` · `infra` · **3 pts**

> En tant que **membre de l'équipe**, je veux un dépôt Git structuré et partagé afin que tout le travail soit versionné et évaluable dès le premier jour.

**Critères d'acceptation**
- Le dépôt `leyton-ml-g05-sujet2` existe et l'encadrant y est invité en lecture au minimum.
- L'arborescence contient `README.md`, `docs/`, `data/`, `src/`, `reports/`, `tests/`, `notebooks/`.
- `.gitignore` exclut `.env`, `data/raw/`, `*.ckpt`, `.cache/`, `__pycache__/`.
- `.env.example` liste toutes les variables d'environnement attendues, sans valeur.
- La branche `main` est protégée : pas de push direct, 1 relecture obligatoire avant fusion.
- Le groupe est inscrit dans le Google Sheet de suivi (une ligne par groupe).

**Tâches**
1. `chore: init repo + arborescence + .gitignore`
2. Ajouter `README.md` squelette (équipe, problème, architecture, installation, résultats)
3. Configurer la protection de `main` + règle de relecture
4. Rédiger `CONTRIBUTING.md` : convention de commits `<composant>: <verbe à l'infinitif>` (ex. `rerank: ajoute le fine-tuning du cross-encoder`)
5. Créer les labels, les 8 milestones et le tableau GitHub Projects
6. Inviter l'encadrant, inscrire le groupe dans le Google Sheet

---

### US-02 — Note de cadrage métier CIR/CII
`P0-bloquant` · `doc` · **5 pts**

> En tant que **membre de l'équipe**, je veux comprendre et reformuler le parcours CIR/CII afin de ne pas construire un outil à côté du besoin réel du consultant.

**Critères d'acceptation**
- `docs/cadrage.md` fait ~1 page et couvre : le parcours CIR/CII, la place du rapport technique justificatif, les critères d'innovation (incertitude scientifique ou technique, verrou levé, démarche expérimentale), ce qu'est un état de l'art attendu en cas de contrôle.
- Le vocabulaire est appuyé sur le **BOFiP** et le **manuel de Frascati**, avec les références citées.
- Un glossaire de 10 à 15 termes est inclus (verrou, état de l'art, incertitude, démarche expérimentale, etc.).
- Chaque membre a lu le sujet et a signé la note (liste de noms en fin de fichier).

**Tâches**
1. Lecture individuelle du sujet par chaque membre
2. Atelier de 1 h : reformulation collective au tableau
3. `docs: ajoute la note de cadrage CIR/CII`
4. Extraire le glossaire dans `docs/glossaire.md`
5. Faire valider la note par l'encadrant ou un intervenant Leyton

---

### US-03 — Schéma d'architecture de bout en bout
`P0-bloquant` · `doc` · **3 pts**

> En tant que **jury**, je veux voir où se situe la brique ML dans la chaîne afin de juger si elle est utile et intégrée, et non plaquée.

**Critères d'acceptation**
- `docs/architecture.md` contient un schéma : *compréhension → requêtes → recherche → re-ranking → rédaction → vérification → export*.
- Chaque bloc indique ses entrées, ses sorties et le format d'échange (JSON nommé).
- La brique ML est localisée explicitement, et le choix du re-ranking est justifié en 1 paragraphe (pourquoi là plutôt qu'ailleurs).
- Le schéma est au format texte versionnable (Mermaid) et non une image opaque.

**Tâches**
1. Dessiner le flux en séance
2. `docs: ajoute le schéma d'architecture (mermaid)`
3. Rédiger la justification du placement de la brique ML
4. Définir et documenter les contrats JSON entre modules

---

### US-04 — Rituels d'équipe et journal de bord
`P1-important` · `chore` · **2 pts**

> En tant que **membre de l'équipe**, je veux des rituels courts et un journal afin que les blocages soient visibles et que la contribution de chacun soit traçable.

**Critères d'acceptation**
- Deux points de 15 min par semaine sont planifiés (jour et heure fixes), format *fait / bloquant / prochain pas*.
- `docs/journal.md` contient une entrée par point, datée.
- Une démo interne de fin de semaine est planifiée : le pipeline tourne de bout en bout, même imparfait.
- Le tableau GitHub Projects a une colonne par état et une personne assignée par tâche.

**Tâches**
1. Fixer les créneaux et les inscrire dans un calendrier partagé
2. Créer `docs/journal.md` avec le gabarit d'entrée
3. Configurer les colonnes et l'automatisation du board GitHub Projects

---

### US-05 — Déclaration de l'usage de l'IA générative
`P0-bloquant` · `doc` · **1 pt**

> En tant que **encadrant**, je veux savoir où l'IA générative a été utilisée afin d'évaluer le travail réel de l'équipe.

**Critères d'acceptation**
- `docs/usage_ia.md` existe et liste, par entrée : l'outil, l'usage, la date, le membre, et **ce qui a été vérifié à la main**.
- Le fichier est mis à jour au fil de l'eau, pas reconstitué la veille du rendu (visible dans l'historique Git).
- La génération des dossiers clients fictifs y est explicitement déclarée.

**Tâches**
1. Créer `docs/usage_ia.md` avec le gabarit de tableau
2. Ajouter un rappel dans le gabarit de pull request

---

# EPIC 1 — Données et sources de recherche

**Objectif** : disposer de dossiers clients fictifs crédibles et d'un accès unifié aux bases bibliographiques.
**Milestone** : M0 · **Phase** : `phase-1` · **Priorité** : `P0-bloquant`

---

### US-06 — Dossiers clients fictifs
`P0-bloquant` · `data-annotation` · **8 pts**

> En tant que **membre de l'équipe**, je veux 3 à 5 dossiers clients fictifs de domaines variés afin de développer et d'évaluer sans jamais toucher à des données réelles.

**Critères d'acceptation**
- 3 à 5 dossiers existent dans `data/dossiers/`, de domaines nettement différents (p. ex. vision industrielle, matériau composite, logiciel de planification).
- Chaque dossier contient **3 à 6 documents internes** : spécification, compte-rendu de réunion, notes d'essais.
- Chaque dossier porte **au moins 2 verrous techniques réels** et des incertitudes identifiables, pas du remplissage.
- Un dossier est **scellé comme jeu de test** : documenté dans `data/README.md`, jamais ouvert pendant le développement.
- Les formats sont mélangés (PDF, DOCX, TXT) pour exercer l'ingestion.
- Aucune donnée réelle, personnelle ou confidentielle. L'usage de l'IA générative pour la rédaction est déclaré dans `docs/usage_ia.md`.

**Tâches**
1. Choisir les domaines et répartir un dossier par membre
2. Rédiger les documents (IA générative + relecture humaine obligatoire)
3. Convertir en PDF / DOCX / TXT
4. `data: ajoute les dossiers clients fictifs d1..d5`
5. Écrire `data/README.md` : description de chaque dossier, verrous attendus, dossier scellé
6. Relecture croisée de crédibilité métier (un dossier relu par son auteur ≠ relecteur)

---

### US-07 — Spike : évaluation des API bibliographiques
`P0-bloquant` · `search` · `spike` · **3 pts**

> En tant que **membre de l'équipe**, je veux savoir quelles API publiques sont exploitables afin de ne pas bâtir la recherche sur une source qui lâchera en janvier.

**Critères d'acceptation**
- OpenAlex, Semantic Scholar, arXiv, Crossref et, si possible, une base de brevets accessible sont testés avec une requête réelle.
- `docs/sources.md` compare pour chacune : couverture, champs de métadonnées disponibles, quotas, authentification requise, conditions d'utilisation, format de réponse.
- Une recommandation écrite désigne la ou les sources primaires et les sources de secours.
- Les conditions d'utilisation et les licences sont vérifiées et citées.

**Tâches**
1. Notebook d'exploration par API
2. `docs: compare les API bibliographiques et recommande`
3. Noter les quotas et les en-têtes de limitation de débit

---

### US-08 — Client de recherche unifié
`P0-bloquant` · `search` · **8 pts**

> En tant que **développeur du pipeline**, je veux un unique client `search/` qui renvoie un format commun afin que le reste du système ignore quelle base l'a fourni.

**Critères d'acceptation**
- `src/search/` expose une fonction unique, p. ex. `search(query, limit, lang) -> list[Source]`.
- `Source` est un modèle validé (Pydantic) : `title`, `abstract`, `authors`, `year`, `identifier` (DOI ou ID natif), `url`, `venue`, `provider`.
- Au moins 2 fournisseurs sont implémentés derrière la même interface.
- Un **cache disque** est actif dès le premier jour : une requête déjà vue ne repart pas sur le réseau.
- Les erreurs 429 et 5xx déclenchent un *retry* avec recul exponentiel, puis un repli sur le fournisseur de secours.
- Le dédoublonnage par DOI (et par titre normalisé à défaut) est testé unitairement.
- Les tests tournent **hors réseau** grâce à des réponses enregistrées.

**Tâches**
1. `search: définit le modèle Source et l'interface provider`
2. Implémenter le fournisseur OpenAlex
3. Implémenter le fournisseur Crossref ou Semantic Scholar
4. `search: ajoute le cache disque des requêtes`
5. `search: ajoute retry, backoff et repli de fournisseur`
6. Dédoublonnage par DOI + titre normalisé
7. Tests unitaires avec réponses enregistrées (fixtures)

---

### US-09 — Configuration unique et secrets
`P0-bloquant` · `infra` · **2 pts**

> En tant que **membre de l'équipe**, je veux un seul point de configuration afin que personne ne code en dur une clé ou un chemin.

**Critères d'acceptation**
- `config.yaml` (ou `settings.py`) centralise : modèles utilisés, seuils, `k` de recherche, graine aléatoire, chemins.
- Les clés d'API viennent uniquement de `.env`, absent du dépôt ; `.env.example` est à jour.
- La graine aléatoire est fixée et lue depuis la configuration.
- Un démarrage sans `.env` donne un message d'erreur explicite, pas une pile d'exceptions.

**Tâches**
1. `infra: centralise la configuration et le chargement des secrets`
2. Validation de la configuration au démarrage
3. Documenter chaque variable dans le README

---

# EPIC 2 — Pipeline de bout en bout (v0 simple)

**Objectif** : produire un premier rapport complet, même médiocre. *Règle d'or : une solution simple qui marche de bout en bout vaut mieux qu'une brique parfaite isolée.*
**Milestone** : M1 · **Phase** : `phase-2` · **Priorité** : `P0-bloquant`

---

### US-10 — Ingestion des documents client
`P0-bloquant` · `ingestion` · **5 pts**

> En tant que **consultant**, je veux déposer un dossier de documents hétérogènes afin que le système en extraie le texte sans travail manuel de ma part.

**Critères d'acceptation**
- PDF, DOCX et TXT sont lus ; un format inconnu est signalé sans faire tomber l'exécution.
- Le texte est nettoyé : en-têtes et pieds de page répétés retirés, césures recollées, espaces normalisés.
- Le texte est découpé en passages de taille bornée avec recouvrement, chaque passage portant `doc_id`, `page`, `offset`.
- La sortie est **un fichier JSON par dossier** dans `data/processed/<dossier>.json`.
- Tests unitaires sur un document de chaque format.

**Tâches**
1. `ingestion: lit PDF, DOCX et TXT`
2. `ingestion: nettoie le texte extrait`
3. `ingestion: découpe en passages avec métadonnées de position`
4. Écriture JSON + validation de schéma
5. Tests unitaires par format

---

### US-11 — Fiche projet extraite par LLM sous schéma strict
`P0-bloquant` · `ingestion` · **8 pts**

> En tant que **consultant**, je veux que le système résume automatiquement le projet du client afin de ne pas réécrire moi-même l'objectif et les verrous.

**Critères d'acceptation**
- La fiche contient : `objectif`, `etat_initial_technique`, `verrous[]`, `incertitudes[]`, `hypotheses_testees[]`, `resultats_essais[]`, `mots_cles_fr[]`, `mots_cles_en[]`.
- La sortie du LLM est **validée par un modèle Pydantic** ; en cas d'échec, une relance avec le message d'erreur est tentée, puis l'échec est journalisé.
- Chaque élément de la fiche porte la référence du passage source (`doc_id`, `offset`) pour permettre la traçabilité.
- Le prompt est versionné dans `src/prompts/` avec un numéro de version.
- Les appels LLM passent par un cache disque (même entrée → même sortie, sans coût).
- La fiche est produite sur les 3 dossiers de développement et relue à la main une fois.

**Tâches**
1. `ingestion: définit le schéma Pydantic de la fiche projet`
2. `ingestion: ajoute le prompt d'extraction versionné`
3. `ingestion: valide et relance en cas de JSON invalide`
4. `infra: ajoute le cache des appels LLM`
5. Relier chaque champ à son passage source
6. Revue manuelle de qualité sur 3 dossiers

---

### US-12 — Génération de requêtes multilingues
`P0-bloquant` · `search` · **5 pts**

> En tant que **système de recherche**, je veux des requêtes variées dérivées de la fiche projet afin de ne pas manquer l'état de l'art pour un simple écart de vocabulaire.

**Critères d'acceptation**
- 5 à 15 requêtes sont produites par dossier, **en anglais et en français**.
- Les requêtes incluent des synonymes et des reformulations, et **au moins une requête par verrou identifié**.
- Chaque requête porte son origine (`verrou_id`, type de reformulation) pour l'analyse d'erreurs ultérieure.
- Les doublons de requêtes sont supprimés après normalisation.

**Tâches**
1. `search: génère les requêtes depuis la fiche projet`
2. Ajouter les variantes par synonymes et les traductions
3. Traçage de l'origine de chaque requête
4. Test : au moins une requête par verrou

---

### US-13 — Collecte et dédoublonnage des candidats
`P0-bloquant` · `search` · **3 pts**

> En tant que **système**, je veux un vivier de 100 à 300 candidats par dossier afin que le re-ranking ait de quoi trier.

**Critères d'acceptation**
- Toutes les requêtes du dossier sont exécutées et les résultats fusionnés.
- Le dédoublonnage se fait par DOI, puis par titre normalisé.
- 100 à 300 candidats sont conservés par dossier, avec les métadonnées complètes.
- Les candidats sont persistés dans `data/candidates/<dossier>.jsonl` pour pouvoir rejouer sans réseau.

**Tâches**
1. `search: exécute le lot de requêtes et fusionne les résultats`
2. Dédoublonnage et contrôle de complétude des métadonnées
3. Persistance JSONL + rapport de collecte (nombre par requête, taux de doublons)

---

### US-14 — Baseline BM25
`P0-bloquant` · `rerank` · **3 pts**

> En tant que **responsable ML**, je veux une baseline BM25 figée afin que tout gain de la brique ML soit mesuré contre une référence honnête.

**Critères d'acceptation**
- BM25 (`rank_bm25`) classe les candidats et renvoie le top 20.
- La baseline est reproductible : même entrée, même ordre (graine et tokenisation fixées).
- La tokenisation et le prétraitement sont documentés dans `docs/choix_techniques.md`.
- La baseline est **gelée** : toute modification ultérieure fait l'objet d'une issue et d'une note dans le rapport d'expériences.

**Tâches**
1. `rerank: ajoute la baseline BM25`
2. Documenter la tokenisation
3. Test de reproductibilité de l'ordre

---

### US-15 — Rédaction minimale du rapport
`P0-bloquant` · `generation` · **8 pts**

> En tant que **consultant**, je veux un rapport complet généré automatiquement afin d'avoir un brouillon à corriger plutôt qu'une page blanche.

**Critères d'acceptation**
- Le LLM ne reçoit **que** les extraits fournis ; aucune connaissance externe n'est sollicitée dans le prompt.
- Chaque affirmation externe porte un identifiant de source au format `[S3]`.
- Le rapport suit le gabarit : *contexte · état de l'art · verrous · travaux réalisés · incertitudes levées · bibliographie*.
- La sortie est déterministe à graine fixée et prompt figé.
- Les 3 dossiers de développement produisent un rapport **sans aucune intervention manuelle**.

**Tâches**
1. `generation: ajoute le gabarit de rapport`
2. `generation: ajoute le prompt de rédaction contrainte v1`
3. Mapper les identifiants `[S#]` vers les sources réelles
4. Test de bout en bout sur 3 dossiers

---

### US-16 — Export Markdown et DOCX
`P1-important` · `generation` · **5 pts**

> En tant que **consultant**, je veux exporter le brouillon en DOCX afin de le retravailler dans mes outils habituels.

**Critères d'acceptation**
- Export Markdown et DOCX fonctionnels.
- La **bibliographie est générée par le code** depuis les métadonnées réelles — **jamais rédigée par le LLM** (test automatique qui le vérifie).
- Le document porte une mention visible : « brouillon généré par IA, à valider par un consultant ».
- Les identifiants `[S#]` du corps renvoient aux entrées numérotées de la bibliographie.

**Tâches**
1. `generation: exporte en Markdown`
2. `generation: exporte en DOCX`
3. `generation: construit la bibliographie depuis les métadonnées`
4. Test : aucune référence présente dans la sortie LLM brute
5. Ajouter le bandeau « brouillon généré par IA »

---

### US-17 — Point d'entrée CLI reproductible
`P0-bloquant` · `infra` · **3 pts**

> En tant que **jury**, je veux lancer `python -m src.run --dossier d1` afin de reproduire un rapport sans lire le code.

**Critères d'acceptation**
- `python -m src.run --dossier d1` produit un rapport de bout en bout.
- Les options couvrent au minimum `--dossier`, `--reranker`, `--no-cache`, `--out`.
- Graine fixée, cache actif : deux exécutions identiques donnent le même rapport.
- Chaque étape est journalisée avec sa durée, le nombre d'appels LLM et le coût estimé.

**Tâches**
1. `infra: ajoute le point d'entrée CLI`
2. `infra: ajoute la journalisation structurée par étape`
3. Compteur d'appels et de coût
4. Test de reproductibilité (deux exécutions, même sortie)

---

### US-18 — Intégration continue minimale
`P1-important` · `infra` · **3 pts**

> En tant que **équipe**, je veux que lint et tests tournent à chaque pull request afin que `main` reste toujours exécutable.

**Critères d'acceptation**
- Un workflow GitHub Actions lance `ruff` (ou `flake8`) + `pytest` sur chaque PR.
- Les dépendances sont figées (`requirements.txt` ou `pyproject.toml` avec versions).
- Les tests ne requièrent **ni réseau ni clé d'API**.
- Le badge d'état CI figure dans le README.

**Tâches**
1. `infra: ajoute le workflow CI (lint + tests)`
2. Figer les dépendances
3. Rendre les tests hors-ligne (fixtures et doublures)

---

# EPIC 3 — Brique ML : re-ranking des sources

**Objectif** : le cœur noté. Répondre à la question du sujet : *comment la solution apprend-elle à trouver, trier et relier les bonnes sources au projet du client ?*
**Milestone** : M2 · **Phase** : `phase-3` · **Priorité** : `P0-bloquant`

---

### US-19 — Définition de la tâche et guide d'annotation
`P0-bloquant` · `data-annotation` · **5 pts**

> En tant que **annotateur**, je veux une échelle de pertinence écrite et exemplifiée afin que deux personnes annotent la même paire de la même façon.

**Critères d'acceptation**
- La tâche est définie : entrée = paire *(fiche projet, source candidate)*, sortie = score de pertinence.
- L'échelle est écrite : **0 = hors sujet · 1 = connexe (même domaine) · 2 = directement utile pour établir l'état de l'art ou le verrou**.
- `docs/guide_annotation.md` donne **au moins 3 exemples par niveau**, dont des cas limites commentés.
- Les règles de départage sont explicites (que faire d'un résumé absent, d'une source non anglophone, d'un brevet).
- L'outil d'annotation est choisi et documenté (feuille partagée ou petite interface).

**Tâches**
1. `docs: ajoute le guide d'annotation v1`
2. Collecter et commenter les exemples par niveau
3. Préparer le support d'annotation (export des paires à annoter)
4. Session de calibrage de 30 min avant l'annotation réelle

---

### US-20 — Construction du jeu de données annoté
`P0-bloquant` · `data-annotation` · **13 pts**

> En tant que **responsable ML**, je veux 400 à 600 paires annotées afin d'entraîner et d'évaluer le re-ranker sur des données qui nous appartiennent.

**Critères d'acceptation**
- 400 à 600 paires annotées sur 4 à 5 dossiers, dans `data/annotations/`.
- Les candidats proposés à l'annotation sont **mélangés** : issus de BM25, d'embeddings et de requêtes variées — pas seulement du top BM25.
- Des **négatifs difficiles** sont inclus : même domaine, mauvais verrou.
- Le format est stable et documenté : `dossier_id`, `source_id`, `label`, `annotateur`, `date`, `commentaire`.
- Une **séance d'annotation collective** est planifiée et tenue (c'est la tâche la plus sous-estimée du projet).
- Point de contrôle au **12 décembre** : si moins de 150 paires, déclencher le plan B (voir `RISK-01`).

**Tâches**
1. `data: échantillonne les paires à annoter (mélange BM25 / embeddings / requêtes)`
2. Ajouter les négatifs difficiles
3. Organiser la séance d'annotation collective
4. `data: ajoute les annotations (lot 1..n)`
5. Script de validation du format et de détection des doublons
6. Point de contrôle d'avancement au 12 décembre

---

### US-21 — Accord inter-annotateurs (kappa de Cohen)
`P0-bloquant` · `data-annotation` · **3 pts**

> En tant que **jury**, je veux une mesure de la qualité d'annotation afin de savoir si les scores du modèle reposent sur des étiquettes fiables.

**Critères d'acceptation**
- **100 paires** sont annotées en double, par deux personnes différentes.
- Le kappa de Cohen est calculé par un script versionné et reporté dans `reports/annotation.md`.
- Si **κ < 0,6**, le guide est clarifié et l'exercice est refait ; l'itération est documentée.
- Les désaccords sont analysés et catégorisés (au moins 10 cas commentés).

**Tâches**
1. `eval: calcule le kappa de Cohen`
2. Double annotation de 100 paires
3. `docs: rapport d'annotation (kappa, désaccords, itérations du guide)`
4. Si nécessaire : guide v2 + re-annotation

---

### US-22 — Découpage par dossier et scellement du jeu de test
`P0-bloquant` · `eval` · **3 pts**

> En tant que **responsable ML**, je veux un découpage par dossier afin que mes scores ne soient pas gonflés par une fuite de données.

**Critères d'acceptation**
- Le découpage se fait **par dossier, jamais par paire** : entraînement (3 dossiers), validation (1), test (1).
- Le jeu de test est **scellé** : jamais utilisé pour choisir un modèle, un seuil ou un hyperparamètre avant la phase 5.
- Un script vérifie l'absence de recouvrement de `source_id` et de doublons entre les jeux.
- Le découpage est figé dans un fichier versionné (`data/splits.json`), pas recalculé à la volée.

**Tâches**
1. `eval: fige le découpage par dossier dans splits.json`
2. `eval: vérifie l'absence de fuite entre les jeux`
3. Documenter la procédure de scellement dans `docs/choix_techniques.md`

---

### US-23 — Re-ranking par embeddings multilingues (zéro-shot)
`P1-important` · `rerank` · **5 pts**

> En tant que **responsable ML**, je veux un classement par similarité sémantique sans entraînement afin de mesurer ce qu'apporte le fine-tuning par la suite.

**Critères d'acceptation**
- Un modèle multilingue (`bge-m3` ou `multilingual-e5`) encode la fiche projet et les candidats.
- La similarité cosinus produit un classement complet des candidats.
- Les embeddings sont mis en cache sur disque (ré-exécution sans recalcul).
- Le modèle et sa version exacte sont figés dans la configuration.

**Tâches**
1. `rerank: ajoute le re-ranking par embeddings multilingues`
2. `rerank: met en cache les embeddings`
3. Mesurer le temps d'encodage par dossier

---

### US-24 — Fusion hybride BM25 + embeddings (RRF)
`P1-important` · `rerank` · **3 pts**

> En tant que **responsable ML**, je veux une fusion lexicale + sémantique afin de disposer d'un plan B solide si le cross-encoder ne bat pas la baseline.

**Critères d'acceptation**
- Une fusion par **Reciprocal Rank Fusion** combine les deux classements.
- Le paramètre `k` de la RRF est réglé sur la **validation uniquement**.
- La configuration de fusion est reproductible et versionnée.

**Tâches**
1. `rerank: ajoute la fusion RRF`
2. Régler `k` sur la validation
3. Comparer à BM25 seul et aux embeddings seuls

---

### US-25 — Cross-encoder fine-tuné
`P0-bloquant` · `rerank` · **13 pts**

> En tant que **consultant**, je veux que les sources vraiment utiles arrivent en tête afin de ne pas lire 100 résumés pour en garder 10.

**Critères d'acceptation**
- Un cross-encoder (`bge-reranker` ou modèle de type `mMiniLM`) est fine-tuné sur les annotations.
- Une **variante entraînée avec perte par paires** est également évaluée.
- Entraînement : quelques epochs, faible taux d'apprentissage, arrêt précoce sur la validation.
- **3 graines** sont utilisées pour mesurer la variance.
- L'entraînement tient sur un GPU gratuit (Colab ou Kaggle) et le notebook ou script est reproductible depuis le dépôt.
- Le modèle est versionné (poids stockés hors dépôt + script de téléchargement) et chargeable par un numéro de version.

**Tâches**
1. `rerank: prépare les données d'entraînement du cross-encoder`
2. `rerank: ajoute le script d'entraînement (point-wise)`
3. `rerank: ajoute la variante à perte par paires`
4. Lancer sur 3 graines et consigner les résultats
5. Versionner le modèle + script de téléchargement
6. `docs: journal d'entraînement (hyperparamètres, durées, courbes)`

---

### US-26 — Tableau d'ablation et métriques
`P0-bloquant` · `eval` · **8 pts**

> En tant que **jury**, je veux un tableau d'ablation chiffré afin de vérifier que l'apport de la brique ML est mesuré et non affirmé.

**Critères d'acceptation**
- Quatre configurations sont comparées : **BM25 · embeddings · hybride RRF · cross-encoder fine-tuné**.
- Les métriques rapportées sont **nDCG@10, Recall@20, MRR et Precision@5**, sur le jeu de test.
- Chaque chiffre est donné en **moyenne ± écart-type sur 3 graines**.
- Le tableau est produit par un script (`python -m src.eval.ablation`), pas rempli à la main.
- Les résultats sont consignés dans `reports/experiments.md` avec la date et la version du modèle.

**Tâches**
1. `eval: implémente nDCG@k, Recall@k, MRR, Precision@k`
2. Tests unitaires des métriques sur des cas calculés à la main
3. `eval: ajoute le script d'ablation multi-graines`
4. `reports: ajoute le tableau d'ablation`

---

### US-27 — Analyse d'erreurs du re-ranker
`P1-important` · `eval` · **5 pts**

> En tant que **jury**, je veux savoir où le modèle se trompe et pourquoi afin de juger la compréhension de l'équipe, pas seulement ses scores.

**Critères d'acceptation**
- **20 cas mal classés** sont extraits et examinés individuellement.
- Ils sont regroupés **par cause** (p. ex. même domaine mauvais verrou, résumé absent, langue, vocabulaire trop général) avec un effectif par catégorie.
- Chaque catégorie est accompagnée d'une piste d'amélioration réaliste.
- L'analyse est dans `reports/error_analysis.md`.

**Tâches**
1. `eval: extrait les N pires cas du jeu de test`
2. Analyse manuelle et catégorisation
3. `reports: ajoute l'analyse d'erreurs`

---

### US-28 — Intégration du re-ranker au pipeline
`P0-bloquant` · `rerank` · `generation` · **5 pts**

> En tant que **consultant**, je veux que seules les sources jugées pertinentes alimentent la rédaction afin que le rapport ne soit pas pollué par du bruit.

**Critères d'acceptation**
- Le re-ranker est appelé dans le pipeline entre la recherche et la rédaction.
- Un **seuil de score**, calibré sur la **validation** (jamais sur le test), filtre les sources transmises au LLM.
- Le choix du seuil et sa calibration sont documentés avec la courbe précision/rappel associée.
- Les scores de re-ranking sont **visibles dans l'interface** et stockés dans le fichier d'audit.
- `--reranker {bm25,embeddings,hybrid,cross-encoder}` permet de rejouer n'importe quelle configuration.

**Tâches**
1. `rerank: branche le re-ranker dans le pipeline`
2. `rerank: calibre le seuil sur la validation`
3. Exposer les scores en sortie et dans l'audit
4. Option CLI de sélection du re-ranker

---

### US-29 — Exemples d'explication du modèle
`P1-important` · `eval` · `doc` · **3 pts**

> En tant que **membre de l'équipe en soutenance**, je veux des exemples concrets afin d'expliquer le comportement du modèle sans me réfugier derrière les métriques.

**Critères d'acceptation**
- **2 ou 3 cas** où le modèle corrige visiblement BM25 sont documentés (source, avant/après, raison).
- **1 cas** où le modèle se trompe est documenté, avec la cause probable.
- Les exemples sont dans `docs/explications_ml.md` et repris dans les slides.

**Tâches**
1. Sélectionner les cas depuis l'analyse d'erreurs
2. `docs: ajoute les exemples d'explication du re-ranker`
3. Préparer la diapositive correspondante

---

### US-30 — Extensions du re-ranking (bonus)
`P3-bonus` · `rerank` · **8 pts**

> En tant que **équipe**, je veux aller plus loin si le temps le permet afin de démarquer le projet.

**Critères d'acceptation** (au moins une des trois, chacune mesurée)
- **Ranking par verrou** : chaque verrou est relié à ses propres sources, et la métrique est calculée par verrou.
- **Diversité par MMR** : les sources redondantes sont détectées et le gain de couverture est mesuré.
- **Distillation** du cross-encoder : réduction du coût d'inférence chiffrée à qualité comparable.

**Tâches**
1. Choisir l'extension en fonction du temps restant
2. Implémenter et mesurer
3. `reports: ajoute l'évaluation de l'extension`

---

# EPIC 4 — Rédaction sourcée et vérification des citations

**Objectif** : aucune affirmation externe sans source, et une **preuve automatique** de cette règle.
**Milestone** : M3 · **Phase** : `phase-4` · **Priorité** : `P0-bloquant`

---

### US-31 — Rédaction contrainte section par section
`P0-bloquant` · `generation` · **8 pts**

> En tant que **vérificateur fiscal**, je veux que chaque affirmation externe du rapport soit attribuée afin de pouvoir la contrôler.

**Critères d'acceptation**
- Le LLM ne reçoit que les extraits retenus (titre, résumé, passages utiles), chacun avec un identifiant.
- La consigne impose : citer chaque affirmation externe `[S#]`, ne rien affirmer hors extraits, écrire **« information non trouvée »** plutôt que d'inventer.
- La rédaction se fait **section par section** (état de l'art, verrous, comparaison aux solutions existantes), pas en un bloc unique.
- Un test automatique détecte toute affirmation externe sans marqueur de source.
- Les prompts sont versionnés et la version est enregistrée dans le fichier d'audit.

**Tâches**
1. `generation: découpe la rédaction par section`
2. `generation: durcit le prompt (abstention explicite, citation obligatoire)`
3. `generation: détecte les affirmations sans source`
4. Versionner les prompts et les journaliser

---

### US-32 — Bibliographie générée par le code
`P0-bloquant` · `generation` · **3 pts**

> En tant que **vérificateur fiscal**, je veux que les références soient construites à partir de métadonnées réelles afin qu'aucune référence ne soit inventée.

**Critères d'acceptation**
- La bibliographie est produite **exclusivement** par le code à partir de `title`, `authors`, `year`, `DOI`.
- Un test garantit que **le LLM n'écrit jamais une référence** (aucune entrée bibliographique dans sa sortie brute).
- Un style de citation unique et cohérent est appliqué.

**Tâches**
1. `generation: formate la bibliographie depuis les métadonnées`
2. Test anti-référence-hallucinée sur la sortie LLM
3. Documenter le style de citation retenu

---

### US-33 — Vérification d'existence des sources
`P0-bloquant` · `verification` · **5 pts**

> En tant que **consultant**, je veux une garantie que chaque source citée existe réellement afin de ne pas présenter une référence fantôme en contrôle.

**Critères d'acceptation**
- Pour chaque source, le **DOI ou l'identifiant est résolu** auprès de Crossref ou OpenAlex.
- Le **titre renvoyé est comparé** au titre stocké (similarité normalisée, seuil documenté).
- Une source non résolue ou dont le titre diverge est **retirée du rapport** et consignée.
- Le rapport de vérification indique : nombre de sources, résolues, rejetées, motifs.
- **Objectif tenu : 0 référence inexistante sur le jeu de test.**

**Tâches**
1. `verification: résout les DOI et identifiants`
2. `verification: compare les titres`
3. `verification: retire et journalise les sources non résolues`
4. Test de bout en bout : 0 référence inexistante

---

### US-34 — Vérificateur de soutien par NLI (seconde brique ML)
`P1-important` · `verification` · **13 pts**

> En tant que **consultant**, je veux savoir si le passage cité **soutient réellement** la phrase afin de corriger en priorité ce qui est douteux.

**Critères d'acceptation**
- Pour chaque phrase citée, un modèle d'**inférence textuelle multilingue** (cross-encoder NLI) juge si le passage source implique la phrase.
- Le verdict est à trois valeurs : **soutenue · partiellement soutenue · non soutenue**.
- Les phrases non soutenues sont **réécrites, supprimées ou signalées au consultant**, selon une politique écrite et configurable.
- Le taux d'affirmations non soutenues est calculé et consigné à chaque exécution.
- Le modèle et sa version sont figés dans la configuration.

**Tâches**
1. `verification: intègre le modèle NLI multilingue`
2. `verification: segmente le rapport en phrases citées`
3. `verification: mappe chaque phrase vers son passage source`
4. `verification: applique la politique de traitement des phrases non soutenues`
5. Mesurer le taux d'affirmations non soutenues avant / après traitement

---

### US-35 — Évaluation du vérificateur de citations
`P0-bloquant` · `eval` · `verification` · **8 pts**

> En tant que **jury**, je veux que le vérificateur soit lui-même évalué afin de savoir si l'on peut se fier à ses verdicts.

**Critères d'acceptation**
- **150 à 200 phrases** sont annotées manuellement (soutenue / non soutenue).
- Des **cas négatifs fabriqués** sont ajoutés en altérant des phrases correctes (inversion de résultat, changement de chiffre, changement de portée).
- **Précision, rappel et F1** du vérificateur sont rapportés, avec la matrice de confusion.
- Le protocole d'annotation est documenté, comme pour le re-ranker.
- Les résultats sont dans `reports/verification_eval.md`.

**Tâches**
1. `data: annote 150-200 phrases pour le vérificateur`
2. `data: fabrique des cas négatifs par altération`
3. `eval: calcule précision, rappel, F1 et matrice de confusion`
4. `reports: ajoute l'évaluation du vérificateur`

---

### US-36 — Marqueurs de confiance pour l'humain dans la boucle
`P1-important` · `generation` · `app` · **3 pts**

> En tant que **consultant**, je veux voir d'un coup d'œil les phrases à faible confiance afin de valider d'abord ce qui est douteux. *L'IA propose, l'expert décide.*

**Critères d'acceptation**
- Les phrases à faible confiance portent un **code visuel** dans le rapport et dans l'interface.
- Les seuils de confiance sont documentés et configurables.
- Les exports Markdown et DOCX conservent ces marqueurs.
- Le rapport affiche en tête un compteur : *n phrases à valider en priorité*.

**Tâches**
1. `generation: ajoute les marqueurs de confiance dans le rapport`
2. `app: affiche les marqueurs dans l'interface`
3. Préserver les marqueurs dans les exports

---

### US-37 — Fichier d'audit de traçabilité
`P0-bloquant` · `verification` · **5 pts**

> En tant que **vérificateur fiscal**, je veux retrouver pour chaque phrase du rapport son origine complète afin de contrôler la chaîne entière.

**Critères d'acceptation**
- Pour **chaque phrase** du rapport, le fichier d'audit conserve : la source, le passage cité, le **score de re-ranking**, le **verdict du vérificateur**, la **version du modèle** et la **version du prompt**.
- Le format est lisible par machine (JSONL) et exportable pour un humain.
- Le fichier d'audit est produit automatiquement à chaque exécution, dans `reports/audit/<dossier>_<horodatage>.jsonl`.
- Un test vérifie que **toute phrase citée du rapport a une entrée d'audit**.

**Tâches**
1. `verification: définit le schéma du fichier d'audit`
2. `verification: écrit l'audit à chaque étape du pipeline`
3. Export lisible (tableau Markdown ou CSV)
4. Test de complétude de l'audit

---

# EPIC 5 — Évaluation et comparaison au rapport manuel

**Objectif** : prouver, chiffres à l'appui, ce que la solution apporte. Le sujet demande explicitement une comparaison avec un rapport rédigé à la main.
**Milestone** : M4 · **Phase** : `phase-5` · **Priorité** : `P0-bloquant`

**Protocole en trois niveaux**

| Niveau | Question | Métriques |
|---|---|---|
| Sélection des sources | Les bonnes sources remontent-elles ? | nDCG@10, Recall@20, MRR, ablation BM25 / embeddings / hybride / cross-encoder |
| Fiabilité du texte | Chaque affirmation est-elle soutenue ? | taux d'affirmations non soutenues, précision et rappel des citations, références inexistantes (cible 0) |
| Utilité métier | Un consultant gagne-t-il du temps sans perdre en qualité ? | couverture des sources clés, temps de rédaction, note de relecture sur grille |

---

### US-38 — Rapport de référence rédigé à la main
`P0-bloquant` · `eval` · **8 pts**

> En tant que **jury**, je veux une référence humaine afin de pouvoir juger l'apport réel du système.

**Critères d'acceptation**
- Un rapport est rédigé **à la main, à deux**, sur le **dossier de test**.
- Le **temps passé est chronométré et consigné**.
- Idéalement, il est relu par un enseignant ou un intervenant Leyton, et la relecture est consignée.
- Il respecte le même gabarit et la **même contrainte de longueur** que le rapport généré.

**Tâches**
1. Planifier le créneau de rédaction manuelle
2. Rédiger et chronométrer
3. `reports: ajoute le rapport de référence manuel + temps passé`
4. Solliciter la relecture externe

---

### US-39 — Grille de relecture en aveugle
`P0-bloquant` · `eval` · **5 pts**

> En tant que **jury**, je veux une comparaison en aveugle afin que le jugement ne soit pas biaisé par la connaissance de l'origine du texte.

**Critères d'acceptation**
- Cinq critères notés de 1 à 5 : **pertinence de l'état de l'art · exactitude · traçabilité · clarté · adéquation aux attentes d'un contrôle fiscal**.
- Les deux rapports sont notés **sans indiquer lequel est généré** (anonymisation vérifiée : pas de bandeau IA, pas de style distinctif résiduel).
- **Au moins deux relecteurs extérieurs au groupe** notent les deux rapports.
- Les notes, les écarts entre relecteurs et les commentaires sont consignés.

**Tâches**
1. `eval: rédige la grille de relecture (5 critères, 1-5)`
2. Anonymiser les deux rapports
3. Recruter et faire noter 2 relecteurs externes
4. `reports: consolide les notes et les commentaires`

---

### US-40 — Couverture des sources clés
`P0-bloquant` · `eval` · **5 pts**

> En tant que **consultant**, je veux savoir quelle part des références indispensables le système retrouve afin de mesurer sa fiabilité de recherche.

**Critères d'acceptation**
- **10 à 15 références indispensables** du dossier de test sont établies **à la main**, avant toute exécution du système.
- La part retrouvée par le système est mesurée (à `k` = 10, 20, 50), par configuration de re-ranking.
- Les références manquées sont analysées une par une (cause probable).

**Tâches**
1. Établir la liste de référence à la main
2. `eval: mesure la couverture des sources clés`
3. Analyser les sources manquées

---

### US-41 — Mesures de coût et de temps
`P1-important` · `eval` · **3 pts**

> En tant que **équipe**, je veux connaître le coût réel par rapport afin de répondre à la question « combien ça coûte » en soutenance.

**Critères d'acceptation**
- Sont mesurés : temps de génération de bout en bout, nombre d'appels LLM, nombre de jetons, **coût estimé en dollars par rapport**.
- La comparaison au temps de rédaction manuelle est explicite.
- Les mesures sont produites automatiquement par le pipeline, pas estimées après coup.

**Tâches**
1. `infra: instrumente le comptage de jetons et de coût`
2. `reports: ajoute le tableau coût / temps`

---

### US-42 — Rapport d'évaluation consolidé
`P0-bloquant` · `eval` · `doc` · **8 pts**

> En tant que **jury**, je veux un document unique rassemblant tous les chiffres afin de vérifier chaque affirmation de la soutenance.

**Critères d'acceptation**
- `reports/evaluation.md` couvre les **trois niveaux** du protocole, avec tableaux et graphiques.
- La grille de notation et **tous les scripts de calcul** sont versionnés et re-exécutables.
- Les résultats sont donnés sur **plusieurs graines**, avec intervalles de confiance quand c'est possible.
- Le **jeu de test est resté intact** jusqu'à cette phase, et le document l'atteste.
- Une section « analyse d'erreurs et limites » classe les défauts : **source hors sujet · verrou manqué · phrase non soutenue · dérive de style**, et dit ce que le système **ne sait pas faire**.
- **Critère de sortie de la phase : chaque affirmation du type « ça marche mieux que X » renvoie à un chiffre de ce rapport.**

**Tâches**
1. `reports: assemble le rapport d'évaluation`
2. Générer les figures par script (pas de capture d'écran)
3. Rédiger la section limites et analyse d'erreurs
4. Relecture croisée par un membre n'ayant pas produit les chiffres

---

# EPIC 6 — Interface, démo, documentation et qualité du dépôt

**Objectif** : un prototype qu'un jury peut utiliser en direct, sur un dépôt propre. **Démarre dès que le pipeline de base tourne** et s'enrichit à chaque phase.
**Milestone** : M5 · **Phase** : `phase-6` · **Priorité** : `P1-important`

---

### US-43 — Interface consultant
`P1-important` · `app` · **13 pts**

> En tant que **consultant**, je veux une interface pour piloter la chaîne et relire le brouillon afin de rester décideur de bout en bout.

**Critères d'acceptation** (Streamlit ou Gradio suffisent)
- **Choix d'un dossier fictif** existant **ou dépôt de nouveaux documents**.
- **Fiche projet extraite affichée et modifiable** par le consultant, les modifications étant reprises par la suite du pipeline.
- **Liste des sources** avec : score de re-ranking, résumé, lien vers l'original, et boutons **accepter / rejeter** dont l'effet est pris en compte à la génération.
- **Génération du rapport** puis **relecture** : chaque phrase est cliquable et montre **sa source, le passage et le verdict de vérification**.
- **Export DOCX et PDF** du brouillon, avec la mention claire « **brouillon généré par IA, à valider** ».
- L'application démarre avec une seule commande documentée.

**Tâches**
1. `app: squelette de l'application et sélection de dossier`
2. `app: dépôt de nouveaux documents`
3. `app: affiche et rend modifiable la fiche projet`
4. `app: liste des sources avec scores, accepter / rejeter`
5. `app: vue de relecture phrase par phrase (source, passage, verdict)`
6. `app: export DOCX et PDF avec mention brouillon IA`
7. Test manuel du parcours complet, consigné

---

### US-44 — Démo de secours
`P0-bloquant` · `app` · **3 pts**

> En tant que **équipe en soutenance**, je veux une démo qui ne dépend ni du réseau ni des API afin qu'une panne ne coûte pas la note.

**Critères d'acceptation**
- Une **vidéo de 3 minutes** du parcours complet est enregistrée et stockée de façon accessible.
- Des **sorties pré-calculées** (cache rempli, rapports générés, audit) permettent de faire tourner la démo **hors ligne**.
- Le mode hors-ligne est **testé sur une machine déconnectée**.
- La procédure de bascule vers le mode de secours est écrite et tient en 5 lignes.

**Tâches**
1. Remplir et figer le cache de démonstration
2. Enregistrer la vidéo de 3 min
3. `docs: procédure de démo de secours`
4. Test réel hors réseau

---

### US-45 — Documentation complète et installation en 3 commandes
`P0-bloquant` · `doc` · **5 pts**

> En tant que **personne extérieure**, je veux installer et lancer le projet en moins de 10 minutes afin de reproduire la démo sans aide.

**Critères d'acceptation**
- `README.md` contient : équipe, problème, architecture, **installation en 3 commandes**, exemple d'exécution, résultats clés, usage de l'IA générative déclaré.
- `docs/` contient : cadrage, architecture, **choix techniques et leurs justifications**, guide d'annotation, limites connues.
- `reports/` contient : évaluation, expériences, rapport de comparaison au rapport manuel.
- **L'installation est vérifiée sur une machine vierge** (ou un conteneur propre) par quelqu'un qui n'a pas écrit le code, en moins de 10 minutes.

**Tâches**
1. `docs: finalise le README (3 commandes, résultats clés)`
2. `docs: ajoute les choix techniques et leurs justifications`
3. `docs: ajoute les limites connues`
4. Test d'installation sur machine vierge, chronométré et consigné

---

### US-46 — Qualité du code et du dépôt
`P1-important` · `infra` · **5 pts**

> En tant que **jury**, je veux un dépôt lisible et un historique parlant afin d'évaluer la qualité du travail et la contribution de chacun.

**Critères d'acceptation**
- Structure modulaire : `ingestion`, `search`, `rerank`, `generation`, `verification`, `app`. Fonctions courtes, types, docstrings.
- Tests `pytest` sur les parties déterministes **et sur le format des sorties** ; CI simple (lint + tests) verte sur `main`.
- Dépendances figées, `.env.example` à jour, `.gitignore` propre, **aucun gros fichier ni clé dans le dépôt** (modèles et données lourdes ailleurs + script de téléchargement).
- **Un commit par tâche**, messages explicites, branches par fonctionnalité, relectures croisées. **Chacun commite sous son nom et régulièrement.**
- Une relecture croisée du dépôt est faite par un membre **qui n'a pas écrit le code** relu.

**Tâches**
1. `chore: réorganise les modules et ajoute types et docstrings`
2. `chore: complète les tests de format de sortie`
3. Vérifier l'absence de secrets et de gros fichiers dans tout l'historique
4. Script de téléchargement des modèles et des données lourdes
5. Tour de relecture croisée du dépôt

---

### US-47 — Suivi des interventions Leyton et de la revue de mi-parcours
`P1-important` · `chore` · `needs-decision` · **2 pts**

> En tant que **encadrant**, je veux voir que les retours de l'entreprise ont été pris en compte afin d'évaluer la qualité des échanges.

**Critères d'acceptation**
- **3 questions précises** sont préparées avant chaque échange avec Leyton.
- Les retours sont consignés dans `docs/retours_leyton.md`, avec **ce qui a été changé en conséquence** (lien vers le commit ou l'issue).
- Les **dates de la revue de mi-parcours et de la soutenance** sont inscrites dans `README.md` et dans les milestones dès qu'elles sont communiquées en séance.

**Tâches**
1. Préparer les questions avant chaque intervention
2. `docs: consigne les retours Leyton et les actions prises`
3. Mettre à jour les dates des jalons dès communication

---

# EPIC 7 — Rendu final et soutenance

**Objectif** : geler, durcir, répéter. La soutenance est **très importante** dans la notation : démo et défense des choix.
**Milestones** : M6, M7 · **Phase** : `phase-7` · **Priorité** : `P0-bloquant`

---

### US-48 — Gel des fonctionnalités (semaine du 11 au 17 janvier)
`P0-bloquant` · `chore` · **3 pts**

> En tant que **équipe**, je veux un périmètre gelé afin de finir ce qui existe plutôt que de commencer ce qui manquera.

**Critères d'acceptation**
- À partir du **11 janvier**, **aucune nouvelle fonctionnalité** : seuls corrections de bugs, évaluation finale et documentation.
- Toute idée nouvelle est versée dans une liste **« après le rendu »** (`docs/apres_rendu.md`) et non implémentée.
- La **relecture croisée du dépôt** est faite par un membre n'ayant pas écrit le code concerné.
- La **reproductibilité est vérifiée sur une machine vierge**.

**Tâches**
1. Annoncer le gel et fermer les issues hors périmètre
2. Créer `docs/apres_rendu.md`
3. Tour de relecture croisée
4. Test de reproductibilité sur machine vierge

---

### US-49 — Préparation de la soutenance
`P0-bloquant` · `doc` · **8 pts**

> En tant que **équipe**, je veux une présentation de 15 à 20 minutes rodée afin de défendre chaque choix sans hésiter.

**Critères d'acceptation**
- Structure respectée (à adapter à la consigne) : **problème métier et enjeu CIR/CII (2 min) · solution, architecture et place de la brique ML (3 min) · démo en direct d'un dossier de bout en bout (5 min) · résultats : ablation, fiabilité des citations, comparaison au rapport manuel (4 min) · limites, éthique, suite possible (2 min)**.
- **Au moins 3 répétitions chronométrées**, dont **une devant des personnes extérieures**.
- Une **séance de questions-réponses piégeuses** est tenue et les réponses sont écrites.
- **Chaque chiffre annoncé renvoie à `reports/evaluation.md`.**

**Tâches**
1. `docs: plan de la soutenance et répartition des prises de parole`
2. Construire les slides (chiffres sourcés)
3. Répétition 1 (interne), 2 (chronométrée), 3 (public externe)
4. `docs: questions-réponses difficiles`

---

### US-50 — Préparation individuelle à la défense technique
`P0-bloquant` · `doc` · **5 pts**

> En tant que **membre de l'équipe**, je veux pouvoir expliquer tout le code du groupe afin que ma contribution individuelle soit reconnue.

**Critères d'acceptation**
- Chaque membre sait répondre, sans notes, à : *pourquoi un cross-encoder plutôt que des embeddings · comment la fuite de données est évitée · que se passe-t-il si une source est fausse · quel est le coût par rapport · quelles sont les limites du kappa obtenu*.
- Une fiche d'une page par module existe dans `docs/modules/`, rédigée par un membre **qui n'en est pas l'auteur principal**.
- Un **test croisé** est tenu : chaque membre présente un module qu'il n'a pas écrit.
- **Critère de sortie : chaque membre peut présenter n'importe quelle partie du projet sans notes.**

**Tâches**
1. Rédiger une fiche par module, en croisé
2. Tenir la séance de test croisé
3. `docs: fiches modules + questions types`

---

### US-51 — Rendu final
`P0-bloquant` · `chore` · **2 pts**

> En tant que **encadrant**, je veux un rendu daté et complet afin d'évaluer exactement ce qui a été livré.

**Critères d'acceptation**
- Le tag Git **`v1.0`** est posé **avant la date limite du 25 janvier 2027**.
- Le dépôt est accessible à l'encadrant.
- Le **rapport final** et la **démo de secours** sont inclus dans le rendu.
- La [checklist finale](#checklist-finale-de-rendu) est intégralement cochée dans une issue dédiée.

**Tâches**
1. Dérouler la checklist finale dans une issue
2. `chore: pose le tag v1.0`
3. Confirmer l'accès de l'encadrant
4. Archiver la démo de secours avec le rendu

---

## Matrice de traçabilité (exigences → stories)

| Exigence du sujet | Stories |
|---|---|
| Prototype produisant un rapport technique complet depuis un dossier client fictif | US-06, US-10, US-11, US-12, US-13, US-15, US-16, US-17, US-31 |
| Traçabilité de chaque source citée | US-32, US-33, US-34, US-37 |
| Comparaison avec un rapport rédigé à la main | US-38, US-39, US-40, US-42 |
| Brique ML utile, intégrée, évaluée, expliquée | US-19 → US-29 (utile : US-25 ; intégrée : US-28 ; évaluée : US-26 ; expliquée : US-27, US-29) |
| Zéro hallucination de référence | US-32, US-33, US-34, US-35 |
| Des chiffres, pas des impressions | US-26, US-35, US-41, US-42 |
| Humain dans la boucle | US-36, US-43 |
| Projet reproductible (3 commandes) | US-17, US-18, US-45, US-48 |
| Équipe homogène | US-04, US-46, US-50 |
| Dépôt Git et qualité du code (noté) | US-01, US-18, US-46 |
| Revues de mi-parcours et interventions Leyton (notées) | US-47 |
| Soutenance (très importante) | US-44, US-49, US-50, US-51 |

---

## Risques suivis comme issues

À créer avec le label `risk`. Chaque issue porte son signal d'alerte en critère de déclenchement et son plan B en tâches.

| ID | Risque | Signal d'alerte | Plan B | Stories liées |
|---|---|---|---|---|
| RISK-01 | Annotation trop lente | moins de 150 paires au **12 déc** | réduire à 300 paires, annoter à plusieurs en séance collective, compléter par des étiquettes faibles issues d'un LLM relues sur un échantillon | US-20 |
| RISK-02 | Cross-encoder qui ne bat pas BM25 | écart nul sur la validation | tester l'hybride BM25 + embeddings, ajouter des négatifs difficiles, **documenter honnêtement le résultat** (c'est valorisé) | US-24, US-25 |
| RISK-03 | Quotas ou pannes des API de recherche | erreurs 429 ou 5xx | cache disque dès le premier jour, corpus de candidats pré-téléchargé et figé pour la démo | US-08, US-44 |
| RISK-04 | Hallucinations persistantes | références ou affirmations non soutenues | rédaction section par section, extraits plus courts, NLI plus strict, suppression automatique des phrases non soutenues | US-31, US-34 |
| RISK-05 | Fuite de données | scores trop beaux | découpage par dossier, jeu de test scellé, vérification des doublons entre jeux | US-22 |
| RISK-06 | Coût ou temps d'appel LLM | budget qui dérape | plafond de dépenses, cache, petit modèle pour l'extraction, gros modèle seulement pour la rédaction finale | US-09, US-41 |
| RISK-07 | Membre indisponible | tâche bloquée | binômes de relecture, documentation courte de chaque module | US-04, US-50 |
| RISK-08 | Dérive du périmètre | nouvelles idées après le **11 janvier** | gel des fonctionnalités, liste « après le rendu » | US-48 |
| RISK-09 | Confidentialité | document réel ou personnel dans le dépôt | uniquement des données fictives ou anonymisées, relecture avant chaque publication | US-06, US-46 |
| RISK-10 | Respect des sources | non-respect des conditions d'utilisation | n'utiliser que des API ouvertes, respecter quotas et licences, citer systématiquement | US-07, US-08 |

---

## Checklist finale de rendu

### Produit
- [ ] Le pipeline produit un rapport complet à partir d'un dossier client fictif **jamais vu**
- [ ] Chaque affirmation externe porte une source, et chaque source est traçable (fichier d'audit)
- [ ] **0 référence inexistante** sur le jeu de test
- [ ] Le rapport est marqué comme brouillon généré par IA, à valider par un consultant

### Brique ML
- [ ] Jeu annoté, guide d'annotation et kappa documentés
- [ ] Découpage par dossier, jeu de test jamais utilisé pour régler le modèle
- [ ] Tableau d'ablation : BM25, embeddings, hybride, cross-encoder
- [ ] nDCG@10, Recall@20, MRR avec écart-type sur plusieurs graines
- [ ] Analyse d'erreurs et explication des choix
- [ ] Vérificateur de citations évalué (précision, rappel, F1)

### Comparaison et évaluation
- [ ] Rapport rédigé à la main, avec le temps passé
- [ ] Relecture en aveugle avec au moins deux relecteurs extérieurs
- [ ] Couverture des sources clés mesurée
- [ ] Coût et temps par rapport documentés

### Dépôt et qualité
- [ ] README complet, installation en 3 commandes, vérifiée sur machine vierge
- [ ] Historique Git régulier, chaque membre y figure
- [ ] Tests qui passent, dépendances figées, aucune clé ni donnée sensible dans le dépôt
- [ ] Déclaration de l'usage de l'IA générative dans `docs/usage_ia.md`
- [ ] Tag `v1.0` posé, dépôt accessible à l'encadrant

### Soutenance
- [ ] Démo en direct répétée et démo de secours prête
- [ ] 3 répétitions chronométrées, dont une devant des personnes extérieures
- [ ] Chacun sait expliquer tout le code et défendre chaque choix
- [ ] Questions difficiles préparées (fuite de données, hallucinations, coût, limites)

---

## Mise en place sur GitHub

Trois fichiers accompagnent ce backlog :

| Fichier | Usage |
|---|---|
| `BACKLOG.md` | ce document — à committer dans `docs/` |
| `build_issues.py` | parse ce document et produit `issues.json` (8 épopées + 51 stories + 10 risques = **69 issues**) |
| `create_github_issues.ps1` | script `gh` qui crée les 32 labels, les 8 milestones et les 69 issues |

**Procédure**

1. Créer le dépôt GitHub et s'y placer.
2. S'authentifier : `gh auth login`.
3. Générer les issues : `python build_issues.py`.
4. Vérifier à blanc : `.\create_github_issues.ps1 -Repo "ilyass-yani/leyton-ml-g05-sujet2" -DryRun`.
5. Créer pour de vrai : même commande sans `-DryRun`.
6. Créer un tableau GitHub Projects, y ajouter toutes les issues, assigner une personne par story.

> Le script est idempotent pour les labels et les milestones, **mais pas pour les issues** : ne lancez la création qu'une fois, ou utilisez `-SkipIssues` pour ne (re)poser que labels et milestones.
> Les épopées sont créées avant les stories : complétez ensuite la section « Stories de cette épopée » de chaque issue `epic` avec les numéros d'issue obtenus.

**Convention d'issue retenue** : une issue par **user story** (pas par tâche), les tâches devenant la checklist du corps de l'issue. Les épopées sont des issues `epic` qui listent leurs stories. C'est le découpage qui donne un historique lisible : un commit par tâche cochée, une PR par story.
