# Choix techniques — Phase 2

## Ingestion

- `pypdf` lit les pages PDF et garde le numéro de page; `python-docx` lit les paragraphes et les tableaux DOCX, dans l'ordre; TXT et Markdown sont lus en UTF-8.
- Les formats inconnus sont ignorés avec un avertissement; un document sans texte, protégé ou abîmé lève `UnreadableDocumentError`, qui arrête tout le dossier.
- Une page vide, ou qui ne porte que son numéro, est listée dans `empty_pages`; dans l'application, le client confirme ces pages ou remplace le document avant l'envoi.
- Un PDF chiffré en AES est refusé même s'il s'ouvre sans mot de passe : le lire demanderait la dépendance `cryptography`.
- Le texte est normalisé sans modifier le contenu sémantique; une ligne d'en-tête/pied est retirée uniquement lorsqu'elle se répète entre pages.
- Les passages sont segmentés à 1 200 caractères avec 150 caractères de recouvrement par défaut. Document d'origine, page et offset caractère du document nettoyé sont conservés.
- Les fichiers `.docx` ont une pagination logicielle non stable; l'ingestion leur donne une page logique unique, pas une pagination visuelle estimée.

## Contrats de données

- `src/models.py` contient tous les types partagés, `src/schema.sql` les tables de la base. Les changer demande l'accord du groupe.
- Un élément du profil vient d'un document (`origin="document"`, passage d'origine obligatoire) ou du consultant (`origin="consultant"`, sans passage). Un élément introuvable vaut `None`, ou une liste vide.
- Une phrase du rapport généré ne peut pas être créée sans `source_id` ni `passage_id`; le passage dit s'il vient d'un document client ou d'une source.
- L'origine affichée est la page pour un PDF, le titre de section pour un Word (`section`, rempli avec US-04).
- `Source.published` garde la précision donnée par la base (année, mois ou jour). Si elle ne permet pas de savoir si la source est antérieure au projet, US-06 devra la signaler.
- Un seul fichier SQLite : les dossiers, documents et corrections dans nos tables; le profil, les sources, le rapport, l'étape et les versions dans celles du checkpointer LangGraph. Rien n'est stocké deux fois.
- L'application écrit déjà dans cette base (`data/private/dossiers/base.sqlite`). Un document existe s'il est dans la base : il y est ajouté en dernier, une fois lu et accepté, donc un dépôt interrompu ne laisse rien de visible.
- LangGraph demande de déclarer les types de l'état (`JsonPlusSerializer(allowed_msgpack_modules=...)`) pour relire une sauvegarde; à faire quand le graphe sera écrit (US-04).
- Les connecteurs renvoient encore `SearchResult`; US-05 les passera à `Source`.
- Question ouverte (US-18) : une phrase écrite par le consultant n'a pas forcément de source, alors que `ReportSentence` l'exige.

## Profil et requêtes

- Le profil utilise des règles déterministes locales. Les champs extraits sont liés à un passage d'origine; les cases absentes restent vides.
- Les requêtes FR/EN sont produites localement depuis les verrous et les mots-clés du profil; elles conservent l'identifiant du verrou et le type de reformulation.

## Recherche et classement

- Les connecteurs normalisent OpenAlex, Crossref, Semantic Scholar et arXiv en métadonnées communes. Le CLI tente le fournisseur choisi en premier, puis des fournisseurs de secours.
- Les réponses sont cachées dans `.cache/search`; les erreurs HTTP 429 et 5xx donnent lieu à un recul exponentiel et à un repli. Les erreurs des fournisseurs sont conservées dans le journal de collecte.
- arXiv est limité à une requête toutes les trois secondes par processus, conformément à ses conditions d'usage.
- Les candidats sont fusionnés par DOI, puis par titre normalisé, et persistés en JSONL. La cible de backlog est de 100–300 candidats par dossier; le nombre réel dépend des résultats des API et doit être vérifié avant l'évaluation ML.
- **Baseline BM25 figée** : `rank_bm25.BM25Okapi`; tokenisation Unicode en minuscules par groupes alphanumériques, sans stemming, tri décroissant par score, puis ordre d'entrée stable en cas d'égalité. Le top 20 est exporté.
- Une modification de cette tokenisation ou de la baseline doit être documentée et mesurée contre la version précédente.

## Rapport et reproductibilité

- Le rédacteur utilise un gabarit déterministe.
- Les références de bibliographie sont assemblées par le code depuis les métadonnées reçues, avec l'identifiant/URL d'origine.
- Deux exports sont générés : Markdown et DOCX; chacun porte la mention visible d'un brouillon à vérifier par un consultant.
- La graine par défaut est 42. Aucune étape actuelle du pipeline ne tire de nombres aléatoires; la graine est consignée pour les étapes stochastiques futures.
- Le cache des requêtes est activé par défaut. `--no-cache` utilise un répertoire temporaire supprimé après l'exécution.

Ces choix livrent un prototype de bout en bout; ils ne constituent pas encore une évaluation de pertinence, une vérification d'appui des citations, ni une décision d'éligibilité CIR/CII.
