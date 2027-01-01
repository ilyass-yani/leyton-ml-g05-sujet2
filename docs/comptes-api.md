# Comptes et clés d'API

Une ligne par service. Chacun garde ses clés dans son `.env` local (modèle : [.env.example](../.env.example)) ;
aucune clé dans le dépôt. Compléter la colonne « Compte créé par » quand le compte existe.

Quotas et conditions bougent vite : les revérifier sur la page officielle **le jour où on écrit le client** du
service, et noter ici la date de vérification. Détail des sources : [sources.md](sources.md).

| Service | Variable(s) | Clé | Inscription / documentation | Compte créé par | Vérifié le |
|---|---|---|---|---|---|
| OpenAlex | `OPENALEX_API_KEY` | gratuite, annoncée obligatoire depuis février 2026 (à confirmer) | [authentification](https://help.openalex.org/api/authentication/) | | |
| Semantic Scholar | `SEMANTIC_SCHOLAR_API_KEY` | gratuite, recommandée (sans clé : pool partagé, HTTP 429 fréquents) | [API](https://www.semanticscholar.org/product/api) | | |
| CORE | `CORE_API_KEY` | gratuite, nécessaire pour le plein texte | [API v3](https://api.core.ac.uk/docs/v3) | | |
| EPO OPS (brevets) | `EPO_OPS_KEY`, `EPO_OPS_SECRET` | gratuite, OAuth2 (clé + secret) | [OPS](https://www.epo.org/en/searching-for-patents/data/web-services/ops) | | |
| Groq (LLM, US-04 et US-21) | `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`; `LLM_READ_DOCUMENTS=oui` pour US-04, dossiers fictifs seulement | gratuite, 100 requêtes et 200 000 tokens par jour et par modèle; activer « Global ZDR » dans Data Controls pour que rien ne soit gardé | [limites](https://console.groq.com/docs/rate-limits), [données](https://console.groq.com/docs/your-data) | IY | 01/01/2027 |
| Crossref | `CROSSREF_MAILTO` | aucune ; adresse de contact pour le polite pool | [accès](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/) | sans objet | |
| arXiv | — | aucune ; une requête toutes les 3 s | [conditions](https://info.arxiv.org/help/api/tou.html) | sans objet | |
| HAL | — | aucune | [API](https://api.archives-ouvertes.fr/docs/search) | sans objet | |

## Machine d'entraînement

| Service | Usage | Accès testé par | Testé le |
|---|---|---|---|
| Colab ou Kaggle | fine-tuning du reranker (US-10), à tester avant le 29/12 | | |
