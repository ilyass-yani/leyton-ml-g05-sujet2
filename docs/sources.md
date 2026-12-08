# Comparatif initial des sources de recherche

État documentaire consulté le **8 décembre 2026**. Les API ont été interrogées depuis l'environnement de développement le 28 novembre 2026 : seule OpenAlex a répondu. Les conditions et quotas doivent être revalidés au moment de l'usage; aucun succès réseau n'est déduit de la documentation.

| Source | Couverture et métadonnées / réponse | Authentification et limites | Conditions / décision |
|---|---|---|---|
| [OpenAlex](https://docs.openalex.org/) | Catalogue large de travaux et autres entités; endpoint Works en JSON, champs titre, auteurs, année, DOI/ID, abstract parfois disponible (index inversé). | Requête sans clé possible; clé gratuite recommandée pour augmenter le budget. Quotas et facturation évoluent : consulter la page officielle. Test réseau local réussi une fois. | Candidat primaire pour la recherche générale. Respecter les quotas et conserver provenance/ID. |
| [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | Métadonnées de publications enregistrées par les membres Crossref; JSON avec titre, auteurs, DOI, dates, URL et parfois résumé. Ce n'est pas un index exhaustif de toute la littérature. | Accès public sans clé pour les requêtes courantes; utiliser une adresse mail/contact et la *polite pool* selon la documentation. Quota exact non figé ici. Test local : expiration TLS, donc accès à revalider. | Source de secours et résolution de DOI. Suivre la politique d'accès et les métadonnées Crossref. |
| [Semantic Scholar Academic Graph API](https://api.semanticscholar.org/api-docs/graph) | Graph académique; API JSON avec titre, résumé, auteurs, année, URL et identifiants externes selon les champs demandés. Couverture et abstracts variables. | Accès public soumis à throttling; clé recommandée pour obtenir des limites dédiées. Le site annonce un plafond de 1 requête/seconde pour les clés nouvellement émises; le pool sans clé peut être plus restrictif. Test local : HTTP 429. | Source de secours après configuration d'une clé et d'un débit prudent; ne pas relancer agressivement en cas de 429. |
| [arXiv API](https://info.arxiv.org/help/api/user-manual.html) | Prépublications arXiv; flux XML Atom avec titre, résumé, auteurs, dates, catégories et identifiant arXiv. Domaine disciplinaire, pas un index général. | API legacy sans clé; règle officielle consultée : au plus une requête toutes les 3 secondes et une connexion à la fois. Test local : erreur de certificat TLS. | Source complémentaire pour disciplines couvertes. Respecter les [conditions d'utilisation](https://info.arxiv.org/help/api/tou.html); métadonnées CC0, mais les textes restent soumis aux droits applicables. |
| [European Patent Office Open Patent Services](https://www.epo.org/en/searching-for-patents/data/web-services/ops) | Données bibliographiques et documents de brevets via OPS; accès via API, champs et portée à confirmer selon service. | Enregistrement et clé requise; quotas de test et de production selon conditions EPO. Pas testé pendant ce spike. | À étudier si les verrous des dossiers exigent des brevets; ne pas supposer que l'accès est déjà disponible. |

## Recommandation provisoire

Commencer avec OpenAlex, et tenter Crossref comme fournisseur de secours/résolution bibliographique. Utiliser Semantic Scholar après obtention d'une clé si le débit est suffisant; appeler arXiv séquentiellement, au plus une fois toutes les trois secondes. La recommandation dépend des tests réels de couverture sur les sujets des dossiers et peut être modifiée après mesure.

## Résultats du spike réseau

| Service | Résultat observé | Suite |
|---|---|---|
| OpenAlex (2026-11-28) | Réponse valide à une requête d'exemple | Ajouter des tests de couverture et vérifier les champs absents |
| OpenAlex (2026-12-08) | Recherche CLI unifiée et réponse valide | Enregistrer les métadonnées et garder la requête reproductible |
| Crossref | Timeout durant négociation TLS | Réessayer depuis le réseau de l'équipe |
| Semantic Scholar | HTTP 429 | Obtenir/configurer une clé, réduire le débit |
| arXiv | Vérification du certificat TLS échouée | Corriger la chaîne de certificats dans l'environnement; ne pas désactiver TLS |
| EPO OPS | Non testé | À décider selon besoin et accès du groupe |

## Références officielles

- OpenAlex : [API](https://docs.openalex.org/) et [authentification / limites](https://help.openalex.org/api/authentication/).
- Crossref : [REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) et [accès/authentification](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/).
- Semantic Scholar : [documentation API](https://api.semanticscholar.org/api-docs/graph) et [présentation des limites](https://www.semanticscholar.org/product/api).
- arXiv : [manuel API](https://info.arxiv.org/help/api/user-manual.html) et [conditions d'utilisation](https://info.arxiv.org/help/api/tou.html).
- EPO : [Open Patent Services](https://www.epo.org/en/searching-for-patents/data/web-services/ops).
