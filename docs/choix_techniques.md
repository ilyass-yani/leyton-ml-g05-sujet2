# Choix techniques — Phase 2

## Ingestion

- `pypdf` lit les pages PDF et garde le numéro de page; `python-docx` lit les paragraphes DOCX; TXT et Markdown sont lus en UTF-8.
- Les formats inconnus sont ignorés avec un avertissement; les formats pris en charge mais illisibles produisent une erreur explicite.
- Le texte est normalisé sans modifier le contenu sémantique; une ligne d'en-tête/pied est retirée uniquement lorsqu'elle se répète entre pages.
- Les passages sont segmentés à 1 200 caractères avec 150 caractères de recouvrement par défaut. `doc_id`, page et offset caractère du document nettoyé sont conservés.
- Les fichiers `.docx` ont une pagination logicielle non stable; l'ingestion leur donne une page logique unique, pas une pagination visuelle estimée.

## Profil et requêtes

- Le profil par défaut utilise des règles déterministes locales. Les champs extraits sont liés à un passage d'origine; les cases absentes restent vides.
- Un extracteur OpenAI-compatible est disponible avec validation Pydantic, un second essai après sortie invalide, et cache disque. Il n'est utilisé qu'avec `--extractor llm` et une configuration explicite. Seuls des documents fictifs ou autorisés doivent être envoyés à un service externe.
- Le prompt de profil est versionné dans `src/prompts/project_profile_v1.txt`.
- Les requêtes FR/EN sont produites localement depuis les verrous et les mots-clés du profil; elles conservent l'identifiant du verrou et le type de reformulation.

## Recherche et classement

- Les connecteurs normalisent OpenAlex, Crossref, Semantic Scholar et arXiv en métadonnées communes. Le CLI tente le fournisseur choisi en premier, puis des fournisseurs de secours.
- Les réponses sont cachées dans `.cache/search`; les erreurs HTTP 429 et 5xx donnent lieu à un recul exponentiel et à un repli. Les erreurs des fournisseurs sont conservées dans le journal de collecte.
- arXiv est limité à une requête toutes les trois secondes par processus, conformément à ses conditions d'usage.
- Les candidats sont fusionnés par DOI, puis par titre normalisé, et persistés en JSONL. La cible de backlog est de 100–300 candidats par dossier; le nombre réel dépend des résultats des API et doit être vérifié avant l'évaluation ML.
- **Baseline BM25 figée** : `rank_bm25.BM25Okapi`; tokenisation Unicode en minuscules par groupes alphanumériques, sans stemming, tri décroissant par score, puis ordre d'entrée stable en cas d'égalité. Le top 20 est exporté.
- Une modification de cette tokenisation ou de la baseline doit être documentée et mesurée contre la version précédente.

## Rapport et reproductibilité

- Le rédacteur par défaut utilise un gabarit déterministe. Un rédacteur LLM optionnel reçoit uniquement le profil extrait et les métadonnées/résumés des candidats retenus; il ne rédige jamais la bibliographie.
- Les références de bibliographie sont assemblées par le code depuis les métadonnées reçues, avec l'identifiant/URL d'origine.
- Deux exports sont générés : Markdown et DOCX; chacun porte la mention visible d'un brouillon à vérifier par un consultant.
- La graine par défaut est 42. Aucune étape actuelle du pipeline ne tire de nombres aléatoires; la graine est consignée pour les étapes stochastiques futures.
- Le cache des requêtes et appels LLM est activé par défaut. `--no-cache` utilise un répertoire temporaire supprimé après l'exécution.
- Le coût LLM est estimé uniquement si les tarifs `LLM_INPUT_USD_PER_1M_TOKENS` et `LLM_OUTPUT_USD_PER_1M_TOKENS` sont configurés; sinon le journal indique `null` lorsque des tokens ont été consommés.

Ces choix livrent un prototype de bout en bout; ils ne constituent pas encore une évaluation de pertinence, une vérification d'appui des citations, ni une décision d'éligibilité CIR/CII.
