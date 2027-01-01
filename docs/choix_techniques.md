# Choix techniques — Phase 2

## Ingestion

- `pypdf` lit les pages PDF et garde le numéro de page; `python-docx` lit les paragraphes et les tableaux DOCX, dans l'ordre; TXT et Markdown sont lus en UTF-8.
- Les formats inconnus sont ignorés avec un avertissement; un document sans texte, protégé ou abîmé lève `UnreadableDocumentError`, qui arrête tout le dossier.
- Une page vide, ou qui ne porte que son numéro, est listée dans `empty_pages`; dans l'application, le client confirme ces pages ou remplace le document avant l'envoi.
- Un PDF chiffré en AES est refusé même s'il s'ouvre sans mot de passe : le lire demanderait la dépendance `cryptography`.
- Le texte est normalisé sans modifier le contenu sémantique; une ligne d'en-tête/pied est retirée uniquement lorsqu'elle se répète entre pages.
- Les passages sont segmentés à 1 200 caractères avec 150 caractères de recouvrement par défaut. Document d'origine, page et offset caractère du document nettoyé sont conservés.
- Un Word n'a pas de page fiable : `page` reste vide et `section` donne le titre de section. Un PDF a les deux; les sous-titres sont gardés (« Verrous > Verrou 1 »).
- Titres d'un Word : styles « Titre 1 » à « Titre 9 » et styles qui en dérivent, sinon un paragraphe court tout en gras. Titres d'un PDF : ligne plus grande que le texte courant, ou en gras à la même taille.
- Un PDF ne stocke que des lignes : elles sont recollées en paragraphes si la police et l'interligne ne changent pas et si la ligne du dessus remplit la largeur. Un paragraphe coupé par un saut de page reste en deux morceaux.
- Un passage ne contient jamais deux sections. L'identifiant d'un document contient son extension : `spec.pdf` et `spec.docx` sont distincts.

## Contrats de données

- `src/models.py` contient tous les types partagés, `src/schema.sql` les tables de la base. Les changer demande l'accord du groupe.
- Un élément du profil vient d'un document (`origin="document"`, passage d'origine obligatoire), d'une traduction par un LLM (`origin="traduction"`, mots-clés anglais seulement, avec le passage du mot français) ou du consultant (`origin="consultant"`, sans passage). Un élément introuvable vaut `None`, ou une liste vide.
- Une phrase du rapport généré ne peut pas être créée sans `source_id` ni `passage_id`; le passage dit s'il vient d'un document client ou d'une source.
- L'origine affichée est la page pour un PDF, le titre de section pour un Word.
- `Source.published` garde la précision donnée par la base (année, mois ou jour). Si elle ne permet pas de savoir si la source est antérieure au projet, US-06 devra la signaler.
- Un seul fichier SQLite : les dossiers, documents, corrections et choix sur les points de différence dans nos tables; le profil, les sources, le rapport, l'étape et les versions dans celles du checkpointer LangGraph. Rien n'est stocké deux fois.
- L'application écrit déjà dans cette base (`data/private/dossiers/base.sqlite`). Un document existe s'il est dans la base : il y est ajouté en dernier, une fois lu et accepté, donc un dépôt interrompu ne laisse rien de visible.
- `src/graph.py` : graphe LangGraph d'un dossier. Il analyse les documents puis attend la validation du profil par le consultant. Tout nouveau type mis dans l'état doit être ajouté à la liste `allowed_msgpack_modules` de ce fichier, sinon LangGraph avertit à la relecture.
- Suivi du dossier : l'étape et l'échec éventuel de l'analyse sont lus dans l'état LangGraph, aucune table en plus. Une analyse sans résultat après 2 minutes est affichée en retard (`ANALYSIS_DELAY`); elle n'est pas arrêtée, et une analyse coupée par un arrêt du serveur est relancée par le consultant, pas automatiquement. Un verrou empêche deux analyses en même temps : la seconde effacerait un profil validé entre-temps. « Sources trouvées » n'est affichée qu'une fois les relances finies, et devient « aucune » si rien n'est trouvé.
- Les connecteurs renvoient encore `SearchResult`; US-05 les passera à `Source`.
- Question ouverte (US-18) : une phrase écrite par le consultant n'a pas forcément de source, alors que `ReportSentence` l'exige.

## Profil et requêtes

- Le profil utilise des règles déterministes locales. Les champs extraits sont liés à un passage d'origine; les cases absentes restent vides.
- Verrous, du plus explicite au moins explicite : « Verrou 1 : … », puis la liste, puis les paragraphes d'une section « Verrous »; si aucun document n'en a, les phrases qui parlent d'un verrou.
- Date de début : lue seulement juste après « date de début », « début du projet » ou « le projet a démarré ». Elle reste vide si le jour manque ou si deux passages donnent des dates différentes.
- Mots-clés français : la liste « Mots-clés : … » du client, sinon les 8 expressions les plus répétées qui apparaissent dans l'objectif, le contexte, les verrous ou les hypothèses. Une expression de deux mots compte plus qu'un mot seul; une phrase copiée ne compte qu'une fois.
- Mots-clés anglais : jamais devinés, le consultant les saisit. L'ancien dictionnaire de 16 termes, calé sur D1 à D3, est retiré. La ligne de commande, qui n'a pas d'écran de correction, garde donc des requêtes anglaises très générales.
- Écran du consultant : un texte inchangé garde son passage d'origine; un texte modifié devient « saisi par le consultant », sans renvoi, car le passage ne dit plus la même chose.
- Pour valider le profil : une date de début réelle et passée, 1 à 7 verrous (limite du générateur de requêtes) et au moins un mot-clé dans chaque langue. Un profil validé est figé; « Rouvrir » le remet en attente. Quand la recherche existera (US-05), le rouvrir obligera à la relancer.
- Les requêtes FR/EN sont produites localement depuis les verrous et les mots-clés du profil; elles conservent l'identifiant du verrou et le type de reformulation.

## Recherche et classement

- Les connecteurs normalisent OpenAlex, Crossref, Semantic Scholar et arXiv en métadonnées communes. Le CLI tente le fournisseur choisi en premier, puis des fournisseurs de secours.
- Les réponses sont cachées dans `.cache/search`; les erreurs HTTP 429 et 5xx donnent lieu à un recul exponentiel et à un repli. Les erreurs des fournisseurs sont conservées dans le journal de collecte.
- arXiv est limité à une requête toutes les trois secondes par processus, conformément à ses conditions d'usage.
- Les candidats sont fusionnés par DOI, puis par titre normalisé, et persistés en JSONL. La cible de backlog est de 100–300 candidats par dossier; le nombre réel dépend des résultats des API et doit être vérifié avant l'évaluation ML.
- **Baseline BM25 figée** : `rank_bm25.BM25Okapi`; tokenisation Unicode en minuscules par groupes alphanumériques, sans stemming, tri décroissant par score, puis ordre d'entrée stable en cas d'égalité. Le top 20 est exporté.
- **Reranker** : `BAAI/bge-reranker-v2-m3` en ONNX int8 avec `onnxruntime`, sans PyTorch dans l'application; un texte à la fois, car en int8 le score dépend sinon des autres textes du lot. Choix, entraînement et mesures : [reranker.md](reranker.md).
- Une modification de cette tokenisation ou de la baseline doit être documentée et mesurée contre la version précédente.

## Points de différence possibles

- Notions comparées : les mots-clés français qui ont un passage d'origine. Un mot-clé saisi par le consultant n'en a pas, il n'est donc pas proposé.
- Comparaison : la même que pour la relance (`_fold` de `broaden.py`), mots entiers, sans accent, ni majuscule, ni « s » final.
- Sans équivalent anglais saisi, une notion absente est « non vérifiable ». Essai du 26/12/2026 avec OpenAlex sur les 24 notions de D1 à D3 : 15 sont absentes en français seul, 13 avec des équivalents anglais, dont 4 présentes dans des sources non retenues (« degré de cure » : 14 sources). Les équivalents de cet essai ne viennent pas d'un consultant.
- Les mots-clés anglais du profil ne servent pas d'équivalents : rien ne dit à quelle notion française ils correspondent.
- La table `points_difference` garde les équivalents et le choix. Changer les équivalents efface le choix; rouvrir le profil transforme une confirmation en « à reconfirmer », car les sources vont changer.

## Alerte sur une phrase reformulée

- Comparaison : la reformulation du consultant contre le passage d'origine. Les phrases du brouillon sont copiées mot pour mot, les comparer à leur passage n'apprendrait rien.
- Modèle : `mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` en ONNX int8 sur CPU, sans fine-tuning : entraîné sur SciFact, il n'a pas fait mieux sur les données de développement.
- Un modèle plus petit (`multilingual-MiniLMv2-L6-mnli-xnli`) est trois fois plus rapide, mais sépare moins bien les phrases françaises (AUC de 0,87 contre 0,97 sur le développement, avec les fichiers ONNX publiés par l'auteur).
- Le seuil est écrit à côté du modèle (`seuil.json`), car il n'est valable que pour lui.
- Toute erreur donne « vérification non faite ». Un passage trop long n'est pas coupé : la partie enlevée pourrait être celle qui soutient la phrase.
- Le journal de l'application note le type de l'erreur, jamais le texte du client.
- Données, mesures, limites, licences et différence avec ALCE : [alerte.md](alerte.md).

## Lecture des documents par un LLM (US-04)

- Les règles tournent toujours en premier. Le LLM choisit ensuite l'objectif, les verrous et les mots-clés, et ses choix remplacent ceux des règles. La date de début, les incertitudes, les hypothèses et les résultats viennent des règles seules.
- Il choisit, il n'écrit pas : chaque élément français doit se trouver dans un passage, avec les mêmes mots dans le même ordre, et c'est le texte du document qui est gardé. Le reste est écarté, et la page du profil dit combien.
- Les mots-clés anglais ne sont pas dans les documents : ils sont marqués comme des traductions, avec le passage du mot français. Le consultant les vérifie avant la recherche.
- Les deux premiers mots-clés de chaque verrou passent en tête, car `generate_queries` les prend par paires, un verrou après l'autre.
- Les documents partent en entier, sans le nom du client, l'identifiant du dossier ni le nom des fichiers (un test le vérifie). Un nom écrit dans un document part avec lui.
- `LLM_READ_DOCUMENTS=oui` est séparé des réglages d'US-21 et éteint par défaut : l'application ne peut pas savoir si un dossier est fictif. Il vaut pour tous les dossiers de l'installation.
- Modèle absent, en panne ou réponse illisible : le profil des règles reste, la page le dit et le journal donne la raison, sans texte du client. L'analyse n'est pas relancée ensuite avec le modèle.
- La réponse, qui contient des phrases du client, est gardée dans `llm-cache/`, à côté de la base.
- Limites : une phrase coupée par un changement de page ou répartie sur deux paragraphes est écartée. Un long dossier peut dépasser la limite du service : les règles prennent alors le relais.

## Reformulation de l'état de l'art par un LLM (US-21)

- Rôle limité : traduire et reformuler une phrase déjà extraite et sourcée. Le code garde la source; le modèle ne renvoie que du texte, relié à son extrait par un numéro.
- Seuls des extraits de publications et de brevets partent vers le modèle. Aucun texte du client, ni son nom, ni l'identifiant du dossier (un test le vérifie).
- `src/llm.py` parle le format d'API d'OpenAI, commun à Groq et aux serveurs locaux comme Ollama : passer de l'un à l'autre ne change que `LLM_BASE_URL`, `LLM_MODEL` et `LLM_API_KEY`.
- Une seule requête par clic, pour tous les extraits. La réponse est gardée dans `llm-cache/`, à côté de la base : la même demande n'est pas renvoyée.
- Contrôles, dans l'ordre : phrase présente, aucun nombre ni nom propre absent de l'extrait, pas de première personne (« nous proposons » attribuerait au client le travail d'un autre), puis l'alerte d'US-14. Une phrase refusée laisse l'extrait, et l'historique compte les refus.
- Sans le modèle de l'alerte, aucune phrase n'est acceptée : une reformulation non vérifiée n'entre pas dans le rapport.
- Limite : ces contrôles réduisent les erreurs, ils ne les excluent pas. L'alerte laisse passer une partie des phrases non soutenues ([alerte.md](alerte.md)) : le consultant compare chaque phrase à son extrait.

## Rapport et reproductibilité

- Le rédacteur utilise un gabarit déterministe.
- Une seule structure du brouillon (`build_draft` dans `src/generation/cir.py`) : rubrique, case, phrases avec leur passage. La page web, le Markdown et le Word la lisent; elle est reconstruite à chaque lecture, jamais stockée.
- Les passages des sources citées sont recalculés par `source_passages()`; l'état ne garde que ceux des documents client. Modifier ce découpage rendrait introuvables les passages des brouillons déjà créés : ils seraient signalés, pas affichés avec une autre source.
- Une phrase n'est reliée à un passage que s'il existe et contient ce texte exact. Sinon elle est marquée « Source introuvable » à l'écran et « passage introuvable » dans les exports.
- Page du brouillon : chaque phrase est un lien ordinaire. HTMX ne remplace que le panneau de la source; sans JavaScript, le même lien recharge la page. Le titre du panneau reçoit le focus, et « Revenir à la phrase » ramène au rapport.
- Seules les adresses en `http` ou `https` données par les bases deviennent des liens.
- Les références de bibliographie sont assemblées par le code depuis les métadonnées reçues, avec l'identifiant/URL d'origine.
- Deux exports sont générés : Markdown et DOCX; chacun porte la mention visible d'un brouillon à vérifier par un consultant.
- La graine par défaut est 42. Aucune étape actuelle du pipeline ne tire de nombres aléatoires; la graine est consignée pour les étapes stochastiques futures.
- Le cache des requêtes est activé par défaut. `--no-cache` utilise un répertoire temporaire supprimé après l'exécution.

Ces choix livrent un prototype de bout en bout; ils ne constituent pas encore une évaluation de pertinence, une vérification d'appui des citations, ni une décision d'éligibilité CIR/CII.
