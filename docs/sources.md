# Comparatif initial des sources de recherche

État documentaire revérifié le **24 décembre 2026**. Les résultats réseau ci-dessous sont les observations de cette date; ils ne garantissent ni le débit ni la disponibilité future.

| Source | Couverture et métadonnées / réponse | Authentification et limites | Conditions / décision |
|---|---|---|---|
| [OpenAlex](https://docs.openalex.org/) | Catalogue de travaux en JSON; le connecteur récupère titre, auteurs, date, DOI/ID et résumé quand disponible. | Clé facultative; crédits et limites dépendent de l'offre et peuvent évoluer. Le client applique un débit prudent et limite chaque réponse à 100 notices. | Interrogé avec succès le 24/12/2026; capture dans `tests/fixtures/search/openalex_response.json`. |
| [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | Métadonnées de publications déposées par les membres Crossref; `GET /works/{doi}` retourne le titre et les dates pour vérifier une notice. La couverture n'est pas exhaustive. | Accès public; `CROSSREF_MAILTO` est facultatif et active le *polite pool*. Les succès et DOI absents sont cachés localement. | DOI de test résolu le 24/12/2026; comparaison du DOI, du titre et de l'année dans US-07. |
| [Semantic Scholar Academic Graph API](https://api.semanticscholar.org/api-docs/graph) | Graph académique en JSON; titre, résumé, auteurs, année/date, identifiants externes et URL selon disponibilité. | Clé facultative; le client temporise à une requête par seconde et respecte les erreurs 429. | Deux requêtes sans clé ont répondu HTTP 429 le 24/12/2026; la réponse d'erreur est enregistrée. Une réponse de recherche réussie reste à capturer après configuration d'une clé. |
| [arXiv API](https://info.arxiv.org/help/api/user-manual.html) | Prépublications en XML Atom; titre, résumé, auteurs, date et identifiant. | Aucune clé; le connecteur sérialise les appels et respecte l'intervalle officiel de 3 secondes. Les résultats sont cachés. | Requête d'exemple réussie le 24/12/2026; capture dans `tests/fixtures/search/arxiv_response.xml`. |
| [HAL](https://api.hal.science/docs/search) | API Solr en JSON; titre, auteurs, date, DOI, URI et résumé selon disponibilité. | Aucun secret requis; le client limite chaque réponse à 100 notices. | Requête d'exemple réussie le 24/12/2026; capture dans `tests/fixtures/search/hal_response.json`. |
| [European Patent Office Open Patent Services](https://www.epo.org/en/searching-for-patents/data/web-services/ops) | OPS donne accès aux données bibliographiques et résumés de brevets via REST/XML; le connecteur normalise numéro, titre, date, résumé et lien Espacenet. | Enregistrement d'une application, clé/secret et jeton OAuth2 requis; quotas soumis aux conditions EPO. | Réponse rejouée depuis `tests/fixtures/search/epo_response.xml`; pas d'identifiants locaux, donc l'accès réel reste à vérifier. |

## Recommandation provisoire

La recherche interroge OpenAlex, Semantic Scholar, arXiv et HAL en parallèle; une panne reste visible sans annuler les autres connecteurs. Crossref est réservé à la vérification des DOI. Les délais imposés par le client sont prudents, pas des quotas contractuels. EPO OPS est activé uniquement lorsque ses deux identifiants sont configurés localement.

## Résultats du spike réseau

| Service | Résultat observé | Suite |
|---|---|---|
| OpenAlex (2026-12-24) | Réponse JSON valide (1 notice) | Capture réutilisée par le test du parseur |
| Crossref (2026-12-24) | DOI `10.1038/nature12373` résolu | Capture réutilisée par les tests de métadonnées |
| Semantic Scholar (2026-12-24) | Deux requêtes sans clé : HTTP 429 | Configurer une clé localement puis compléter une capture de succès |
| arXiv (2026-12-24) | Réponse Atom valide (1 notice) | Capture réutilisée par le test du parseur |
| HAL (2026-12-24) | Réponse JSON valide (1 notice) | Capture réutilisée par le test du parseur |
| EPO OPS (2026-12-24) | Non testé, identifiants absents | Configurer les identifiants privés pour vérifier un appel en ligne |

## Références officielles

- OpenAlex : [API](https://docs.openalex.org/) et [authentification / limites](https://help.openalex.org/api/authentication/).
- Crossref : [REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) et [accès/authentification](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/).
- Semantic Scholar : [documentation API](https://api.semanticscholar.org/api-docs/graph) et [présentation des limites](https://www.semanticscholar.org/product/api).
- arXiv : [manuel API](https://info.arxiv.org/help/api/user-manual.html) et [conditions d'utilisation](https://info.arxiv.org/help/api/tou.html).
- EPO : [Open Patent Services](https://www.epo.org/en/searching-for-patents/data/web-services/ops).
