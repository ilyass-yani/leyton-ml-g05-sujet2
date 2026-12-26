# Avancement des cartes

Suivi des 30 cartes du backlog (`docs/plan/issues.tex`). À mettre à jour **dans la même PR** que le travail
qui fait avancer une carte (voir `CONTRIBUTING.md`, « Avancer une carte »).

Statuts : **À faire** → **Validée** (critères et tâches relus et acceptés, on peut coder) → **En cours**
→ **Terminée** (tâches fusionnées, critères vérifiés devant un autre membre).

Lots : A données et évaluation, B brique ML, C recherche de sources, D compréhension et rapport,
E interface et coordination. Référents à choisir en réunion.

## Cartes

| Carte | Titre | Priorité | Lot | Statut | Fait (date, PR) |
|---|---|---|---|---|---|
| US-01 | Déposer ses documents | Must | E | En cours | 17/12 : squelette FastAPI + Jinja2 + HTMX ; création de dossier et dépôt PDF/DOCX ; 22/12 : noms de fichiers invalides refusés, HTMX en local, échec d'envoi affiché |
| US-02 | Être prévenu d'un document illisible | Must | D | En cours | 22/12 : lecture dès le dépôt, refus nommé (scan, protégé, abîmé), pages sans texte à confirmer, envoi du dossier |
| US-03 | Suivre l'avancement de son dossier | Should | E | À faire | |
| US-04 | Vérifier ce que l'outil a compris du projet | Must | D | En cours | 22/12 : extraction du profil depuis Word et PDF (verrous, objectif, date de début, mots-clés), chaque élément avec son passage ; 23/12 : écran du consultant (corriger, valider, rouvrir), analyse lancée à l'envoi |
| US-05 | Chercher dans des bases scientifiques reconnues | Must | C | En cours | 24/12 : critères et tâches validés par BS ; implémentation sur `search/us-05-bases_BS` |
| US-06 | Aucune source postérieure au projet | Must | C | En cours | 24/12 : critères et tâches validés par BS ; filtre conservateur en cours sur `search/us-06-prior-art_BS` |
| US-07 | Aucune référence inexistante | Must | C | En cours | 24/12 : contrôle Crossref implémenté sur `search/us-07-doi-check_BS` ; 110 tests et Ruff passent ; relecture croisée à faire |
| US-08 | Voir aussi les brevets antérieurs | Should | C | En cours | 24/12 : connecteur EPO OPS et intégration conditionnelle sur `search/us-08-patents_BS` ; 115 tests et Ruff passent ; accès réel à valider avec les identifiants EPO |
| US-09 | Élargir la recherche quand elle donne trop peu | Should | C | En cours | 25/12 : critères et tâches validés ; boucle de relance dans le graphe sur `search/us-09-relance_coco` ; règle de pertinence provisoire en attendant US-10 ; relecture croisée à faire |
| US-10 | Les sources les plus proches du verrou en tête | Must | B | En cours | 25/12 : critères validés ; score, passage et choix BM25 ou reranker sur `ml/us-10-reranker_coco` ; 26/12 : comparaison sur 60 requêtes de développement documentée ; reste le fine-tuning et la mesure finale, bloqués par EN-04 |
| US-11 | Des corrections qui servent aux dossiers suivants | Should | B | En cours | 25/12 : critères et tâches validés ; enregistrement et export en paires d'entraînement sur `ml/us-11-corrections_coco` ; 26/12 : export vérifié sur données fictives, intégration des actions hors périmètre, réentraînement facultatif |
| US-12 | Un brouillon qui suit la trame CIR | Must | D | En cours | 26/12 : critères et tâches validés, trame CIR, gabarits et tests sur `ml/us-12-trame-cir_coco`, relecture à faire |
| US-13 | Des points de différence proposés | Should | D | En cours | 26/12 : critères et tâches validés par OY ; calcul des notions, page avec leur passage, équivalents anglais et choix du consultant sur `ui/us-13-points-difference_OY` ; relecture croisée à faire |
| US-14 | Une alerte sur les extraits mal choisis | Could | B | À faire | |
| US-15 | Voir les dossiers à relire | Should | E | En cours | 26/12 : critères et tâches validés par OY ; états de la recherche et du brouillon, lien vers le brouillon et remarques (PR #93, fusionnée) ; critères à vérifier devant un autre membre |
| US-16 | Remonter d'une phrase à sa source | Must | D | En cours | 26/12 : critères et tâches validés par OY ; brouillon sur sa propre page, source de chaque phrase à côté, structure unique pour l'écran et les exports (PR #95, fusionnée) ; critères à vérifier devant un autre membre |
| US-17 | Retirer ou ajouter une source | Must | B | À faire | |
| US-18 | Modifier puis valider le rapport | Must | E | À faire | |
| US-19 | Retrouver les versions précédentes | Should | E | À faire | |
| US-20 | Exporter le rapport en Word | Must | D | À faire | |
| EN-01 | Mettre en place le travail d'équipe | Must | E | En cours | 17/12 : `.env.example` complet, `docs/comptes-api.md` |
| EN-02 | Poser les questions à Leyton et à l'encadrant | Must | E | À faire | |
| EN-03 | Fusionner la phase 2 | Must | D | En cours | 22/12 : pipeline de la phase 2 et CI fusionnés, code LLM retiré |
| EN-04 | Jeu d'évaluation scellé | Must | A | À faire | |
| EN-05 | Mesure : script d'évaluation et score BM25 | Must | A | En cours | 17/12 : Recall@k, nDCG@k, bootstrap et tests |
| EN-06 | Comparaison avec un rapport écrit à la main | Must | A | À faire | |
| EN-07 | Tests de bout en bout | Should | A | À faire | |
| EN-08 | Documentation | Must | A | À faire | |
| EN-09 | Soutenance | Must | E | À faire | |
| EN-10 | Contrats de données (`src/models.py`) | Must | D | En cours | 22/12 : `src/models.py`, `src/schema.sql` et tests ; dossiers et documents de l'application dans la base ; à relire et figer par le groupe |

## Journal

Une ligne par carte validée ou terminée, la plus récente en bas : `JJ/MM : carte, ce qui a été fait, PR`.

- 17/12 : plan de travail et backlog ajoutés dans `docs/plan/` ; suivi de l'avancement mis en place.
- 17/12 : EN-01, EN-05, US-01 validées puis En cours : variables d'API et tableau des comptes ; fonctions de mesure (`src/evaluation/`) ; squelette de l'application web (`src/app/`).
- 17/12 : US-01, dépôt des documents : création d'un dossier client, dépôt de plusieurs PDF/DOCX, refus nommé (format, faux fichier, vide, trop gros, doublon), rangement dans `data/private/dossiers/` ; reste à vérifier les critères devant un autre membre.
- 22/12 : US-01, finitions du dépôt : un nom de fichier que le disque ne peut pas enregistrer (« : », « ? », trop long) est refusé avec un message, HTMX 2.0.4 servi depuis `src/app/static/` (la démo marche sans réseau), un envoi qui échoue s'affiche ; parcours testé dans Edge ; reste à vérifier les critères devant un autre membre.
- 22/12 : EN-03 validée puis En cours : `feat/phase-2-pipeline` fusionnée sans son code LLM (client, extracteur, rédacteur, prompts, options du CLI) ; CI sous Python 3.11 et 3.14 (FastAPI n'accepte plus 3.10) ; `pypdf` passé de 6.2.0 à 7.4.2 (failles connues) ; reste la relecture par un autre membre.
- 22/12 : US-02 validée puis En cours : chaque document est lu dès le dépôt et refusé avec un message précis s'il est scanné, protégé ou abîmé ; des pages sans texte sont signalées, le client les confirme ou remplace le document ; « Envoyer mon dossier » relit tout puis ferme le dépôt (l'analyse y sera branchée avec US-04) ; tableaux Word lus ; dates en JJ/MM/AAAA ; parcours testé dans Edge ; reste à vérifier les critères devant un autre membre.
- 22/12 : EN-10 validée puis En cours : un seul fichier de contrats (`src/models.py`, à la place de `src/ingestion/schemas.py`) avec la date de début, la source normalisée, la phrase du rapport et l'état LangGraph ; schéma de la base (`src/schema.sql`) ; sauvegarde et reprise LangGraph essayées avec ces contrats ; reste la séance du groupe pour les relire et les figer, puis le passage de l'application du disque à SQLite.
- 22/12 : EN-10, l'application passe à la base SQLite : dossiers, documents et confirmations sont dans `data/private/dossiers/base.sqlite`, les fichiers PDF et DOCX restent à côté ; deux noms qui ne diffèrent que par les majuscules sont refusés ; un document ne peut plus arriver après l'envoi du dossier ; les dossiers créés avant ce changement ne sont pas repris (données fictives, à recréer).
- 22/12 : US-04 validée puis En cours, première partie (extraction) : titres et sections reconnus dans les Word et les PDF, verrous en liste, en paragraphe ou en sous-titre, date de début lue ou laissée vide si elle est incomplète ou contradictoire, mots-clés français tirés du texte avec leur vrai passage ; D1 passe en 2 Word et 2 PDF avec une date de début fictive ; reste l'écran de correction et de validation du consultant.
- 23/12 : US-04, seconde partie : « Envoyer mon dossier » lance l'analyse dans un graphe LangGraph (`src/graph.py`), qui attend ensuite le consultant ; vue consultant avec la liste des dossiers envoyés et l'écran du profil (origine de chaque élément, élément vide marqué, correction, validation, réouverture) ; une analyse qui échoue est signalée et peut être relancée ; nouvelles dépendances `langgraph` et `langgraph-checkpoint-sqlite` ; parcours de D1 testé dans Edge ; reste à vérifier les critères devant un autre membre.
- 24/12 : US-05 à US-08 : critères et tâches relus et validés par BS avant développement ; branches dédiées suffixées `_BS`, dépendances inter-branches documentées ; identifiants EPO non configurés dans l'environnement.
- 24/12 : US-05 : adaptateurs OpenAlex, Semantic Scholar, arXiv et HAL ; collecte LangGraph parallèle après validation du profil ; fusion DOI, normalisation `Source`, cache et fixtures publiques; 97 tests et Ruff passent ; Semantic Scholar est limité à HTTP 429 sans clé, relecture croisée à faire.
- 24/12 : US-06 : filtre d'antériorité partagé, sources postérieures, datées trop grossièrement ou sans date exclues avec motif visible ; tests ciblés, Ruff et vérification du diff passent. La suite complète a 99 tests réussis et un échec préexistant dans `test_crossref_preserves_missing_title_as_missing` (hors US-06) ; relecture croisée à faire.
- 24/12 : US-07 : lookup DOI exact Crossref, comparaison titre/année, cache positif/négatif et exclusion explicite des DOI inconnus ou incohérents ; endpoint vérifié en ligne avec un DOI public ; le test Crossref préexistant est corrigé ; 110 tests, Ruff et `git diff --check` passent ; relecture croisée à faire.
- 24/12 : US-08 : connecteur EPO OPS OAuth2, XML biblio/résumé, Source brevet (numéro, titre, date, résumé, Espacenet) et filtre US-06 ; 115 tests, Ruff et `git diff --check` passent ; accès EPO réel non vérifiable sans identifiants locaux, relecture croisée à faire.
- 25/12 : US-09 validée puis En cours : sous 10 sources pertinentes (au moins 2 mots-clés du profil dans le titre ou le résumé), le graphe relance jusqu'à 2 fois, d'abord par paires de mots-clés, puis avec les termes des sources trouvées ; relances et comptes affichés au consultant ; corrigé au passage : une deuxième collecte sur le même dossier (profil rouvert puis revalidé) plantait ; règle à remplacer par le score du reranker (US-10) ; reste la relecture par un autre membre.
- 25/12 : US-10 validée (critères simplifiés dans `issues.tex` : faire mieux que BM25 en Recall@10 et nDCG@10 sur le jeu scellé) puis En cours : les 20 sources les plus proches du verrou en tête, avec score et phrase justificative ; choix BM25 (par défaut) ou `bge-reranker-v2-m3` en ONNX int8 sur CPU, repli visible sur BM25 si le modèle manque ; scripts reproductibles pour les paires LitSearch et unarXive_citrec, le fine-tuning et la comparaison (`docs/reranker.md`) ; restent le dossier pilote et le jeu scellé (EN-04), puis le fine-tuning sur Colab ou Kaggle, la mesure finale et la relecture par un autre membre.
- 25/12 : US-11 validée puis En cours : chaque correction de source (dossier, copie de la source, retrait ou ajout, date) s'enregistre dans la base et s'exporte au format d'entraînement du reranker (`src/training/export_corrections.py`, `docs/reranker.md`) ; aucun écran ne l'appelle encore, les boutons retirer et ajouter relèvent de US-17 ; réentraînement non fait, faute de corrections et de jeu scellé (EN-04) ; relecture par un autre membre à faire.
- 26/12 : US-10 en cours. Résultats du modèle de base retrouvés dans le journal de comparaison et consignés dans `docs/reranker.md`. Sur 60 requêtes de développement, BGE gagne 13,3 points de Recall@10 et 10,1 points de nDCG@10 par rapport à BM25.
- 26/12 : US-11 en cours. Vérification hors ligne du stockage et de l’export des corrections fictives. Relecture croisée à faire.
- 26/12 : US-12 validée puis en cours. Fiche descriptive du guide CIR 2025, neuf gabarits Jinja2, citations paginées et sélection BM25 puis BGE en option. Brouillon visible après classement et exportable par la CLI. Comparaison au modèle Leyton et relecture croisée à faire.
- 26/12 : US-15 validée par OY, critères précisés dans `issues.tex` : date d'envoi au lieu de la date de dépôt (qui n'est pas enregistrée), clic vers le brouillon s'il existe, sinon vers le profil, erreurs de recherche signalées.
- 26/12 : US-15 en cours : la liste du consultant distingue « Recherche non terminée » et « Brouillon prêt à relire », ouvre directement le brouillon s'il existe et signale les erreurs de recherche ou l'absence de source ; une recherche plantée s'affiche comme une recherche en cours, il faut rouvrir puis revalider le profil ; « rapport validé » viendra avec US-18 ; 162 tests et Ruff passent, lien testé dans Edge ; reste la relecture par un autre membre.
- 26/12 : US-15, test instable corrigé : `test_list_shows_a_running_search` lisait parfois la liste avant que LangGraph ait enregistré l'état en arrière-plan ; il attend maintenant cet enregistrement (5 secondes au plus). L'application ne change pas.
- 26/12 : US-16 validée par OY, critères précisés dans `issues.tex` : page (PDF) ou section (Word), phrase surlignée dans son passage, numéro et lien des brevets, usage au clavier, message clair si la source est introuvable.
- 26/12 : US-16 en cours : une seule structure (rubrique, case, phrases avec leur passage) alimente la page web, le Markdown et le Word, sans changer les gabarits de la trame ni l'état LangGraph ; nouvelle page du brouillon, rapport à gauche et source à droite (document client, publication ou brevet), utilisable au clavier et sans JavaScript ; une source introuvable est signalée ; exports de D1, D2 et D3 identiques avant et après ; 178 tests et Ruff passent, parcours testé dans Edge ; les Word du client restent sans citation tant qu'US-12 exige une page ; reste la relecture par un autre membre.
- 26/12 : US-13 validée par OY, critères précisés dans `issues.tex` : sans équivalent anglais saisi, une notion est « non vérifiable », jamais une différence ; une notion présente dans des sources non retenues est signalée ; un point confirmé n'entre pas dans le rapport. Essai sur les 24 notions de D1 à D3 avec OpenAlex : 15 sont absentes en français seul, 13 avec l'anglais, dont 4 présentes dans des sources non retenues. La table des choix (`schema.sql`) attend l'accord du groupe.
- 26/12 : US-13 en cours : nouvelle page qui classe les notions du client (point de différence possible, non vérifiable, déjà présente) et montre leur passage avec l'écran d'US-16 ; équivalents anglais, confirmation et rejet gardés dans la table `points_difference`, ajoutée à `schema.sql` avec l'accord du groupe ; si le profil est rouvert, un rejet reste et une confirmation est à refaire ; aucun point n'entre dans le rapport ; 197 tests et Ruff passent, parcours au clavier et redémarrage testés ; la comparaison cherche les mots exacts ; reste la relecture par un autre membre.
