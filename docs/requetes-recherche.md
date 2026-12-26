# Requêtes de recherche scientifique

## Profil et génération

La recherche démarre après validation du profil consultant. `generate_queries` utilise les verrous vérifiés et leurs mots-clés français/anglais, produit au plus cinq variantes par verrou, dédoublonne les variantes normalisées et limite la collecte à 15 requêtes. Si aucun verrou n'existe, l'objectif validé sert de repli. Les requêtes, leur langue et le verrou source gardent leur identifiant pour l'audit.

## APIs interrogées

OpenAlex, Semantic Scholar, arXiv et HAL disposent chacun d'un nœud LangGraph. EPO OPS ajoute un nœud brevet lorsque ses deux identifiants sont configurés. Les fournisseurs travaillent en parallèle; les requêtes d'un même fournisseur restent séquentielles afin de respecter les débits. Chaque appel utilise un cache par requête et fournisseur. Une erreur de fournisseur reste visible et n'interrompt pas les autres nœuds. Les appels échoués ne sont pas mis en cache.

| Base | Requête/API | Date conservée | Débit local |
|---|---|---|---|
| OpenAlex | `GET /works?search=...&per-page=...`; abstract reconstruit depuis l'index inversé | `publication_date` exacte fournie, sinon année | délai global prudent; clé facultative via `OPENALEX_API_KEY` |
| Semantic Scholar | `GET /graph/v1/paper/search`, avec les champs titre, abstract, auteurs, année, date, identifiants et URL | `publicationDate`, repli à l'année | maximum local 1 requête/s; clé facultative via `SEMANTIC_SCHOLAR_API_KEY` |
| arXiv | `GET /api/query?search_query=all:...`; flux Atom | date de publication complète | un appel toutes les 3 secondes, sérialisé globalement |
| HAL | `GET /search/` avec une requête Solr sur le titre ou le résumé | année produite, sauf date plus précise dans la réponse | réponse plafonnée à 100 notices |
| EPO OPS | OAuth2 client credentials, puis `GET /published-data/search/biblio,abstract?q=ti=...` | date de publication de la notice ; numéro, titre, résumé, lien Espacenet | nœud activé si `EPO_OPS_KEY` et `EPO_OPS_SECRET` sont présents ; réponse XML et token mis en cache |

Les limites d'API changent : les délais ci-dessus sont des protections locales conservatrices, pas une garantie de quota. Les documentations consultées et les essais du 24/12/2026 sont dans [sources.md](./sources.md).

Le connecteur EPO limite le résultat avec l'en-tête `Range`, met en cache le jeton jusqu'à son expiration et utilise le numéro de publication comme identité afin de ne pas fusionner deux brevets partageant un titre.

Crossref n'est pas un fournisseur de collecte dans cette étape; son interrogation par DOI relève du contrôle US-07.

## Vérification des DOI (US-07)

Chaque notice portant un DOI est résolue par l'endpoint exact `GET /works/{doi}` de Crossref. Le DOI, le titre (normalisé pour ignorer la casse et la ponctuation) et l'année doivent correspondre; un DOI absent, une réponse incomplète, un désaccord de métadonnées ou une panne sont signalés et écartés des sources transmises au rapport. Les notices sans DOI restent distinctes et ne sont pas présentées comme vérifiées par Crossref. Les réponses positives et négatives sont cachées par DOI; les erreurs transitoires ne le sont pas.

## Relance d'une recherche trop pauvre (US-09)

Une source est comptée comme pertinente si son titre ou son résumé contient au moins deux mots-clés distincts du profil validé, français ou anglais (accents, majuscules et « s » final ignorés ; un seul suffit si le profil n'en a qu'un). Le compte se fait après les filtres d'antériorité et de DOI. Sous 10 sources pertinentes, le nœud `chercher_sources` du graphe se rappelle, au plus deux fois et avec au plus 8 requêtes par relance :

1. **relance 1** : paires de mots-clés, sans la phrase du verrou, trop longue pour les bases ;
2. **relance 2** : un mot-clé du projet et un terme fréquent des sources déjà pertinentes qui contiennent ce mot-clé ; sans aucune source pertinente, chaque mot-clé seul.

Les nouvelles sources s'ajoutent aux anciennes sans doublon ; leur identifiant commence par le numéro de la relance (`R1-S4`). Si toutes les bases échouent, il n'y a pas de nouvelle relance et les résultats déjà trouvés sont gardés. L'écran du consultant indique le nombre de relances, le compte après chacune et si le résultat reste sous le seuil. Une source non pertinente au sens de cette règle reste affichée : la règle décide seulement s'il faut relancer.

Les valeurs (2 mots-clés, 10 sources, 2 relances, 8 requêtes) sont des choix de départ dans `src/search/broaden.py`, pas des mesures. Le score du reranker (US-10) pourra remplacer la règle des mots-clés quand un seuil aura été calé sur le dossier pilote. Le CLI `src.run` n'utilise pas le graphe et ne relance pas.

## Normalisation et fusion

Chaque adaptateur convertit les métadonnées disponibles en `SearchResult`; le collecteur produit ensuite le contrat partagé `Source`. Les dates gardent leur précision native (`AAAA`, `AAAA-MM` ou `AAAA-MM-JJ`); aucun jour ou mois n'est inventé. Les DOI sont normalisés en minuscules sans préfixe `doi.org`. Les doublons sont fusionnés d'abord par DOI; un titre normalisé peut relier une notice sans DOI à une notice DOI, mais deux DOI explicitement différents ne sont pas fusionnés sur le seul titre. Les champs absents peuvent être complétés à partir d'une notice jumelle; la provenance des requêtes et l'identifiant fournisseur restent auditables.

Les sources sont conservées dans l'état LangGraph du dossier, après validation du profil. Le collecteur utilise un `thread_id` séparé du graphe de profil afin de ne pas écraser l'état de validation.

## Antériorité (US-06)

Chaque date de publication est traitée comme un intervalle : une année ou un mois ne devient pas artificiellement une date précise. Une notice n'est gardée que si sa date la plus tardive possible est au plus égale au début du projet. Les publications certainement postérieures, les dates absentes/invalides et les dates partielles qui chevauchent le début sont écartées avec un motif affiché au consultant. Si la date de début manque, aucune source n'est retenue.

## Fixtures hors ligne

`tests/fixtures/search/` contient des réponses publiques capturées le 24/12/2026 pour OpenAlex, arXiv et HAL; elles sont rejouées au travers d'un transport `unittest.mock.Mock`. Semantic Scholar a renvoyé HTTP 429 sans clé sur cet environnement : le corps de cette erreur est enregistré, et le parseur de réponse réussie est couvert par un mock de la forme JSON documentée. Une fixture de réponse Semantic Scholar réussie reste à capturer avec une clé de test. Aucune donnée de dossier client ni aucun secret ne figure dans les requêtes ou fixtures.
