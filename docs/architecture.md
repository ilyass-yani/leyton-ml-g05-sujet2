# Architecture cible

## Parcours

```mermaid
flowchart LR
    A[Dossier projet fictif] --> B[Ingestion et fiche projet]
    B --> C[Verrou et requêtes]
    C --> D[OpenAlex / Semantic Scholar / arXiv / HAL]
    D --> E[Normalisation et dédoublonnage]
    E --> F[Baseline puis re-ranking]
    F --> G[Sources retenues et extraits]
    B --> H[Rédaction contrainte]
    G --> H
    H --> I[Vérification références et citations]
    I --> J[Rapport Markdown / DOCX + audit]
```

## Composants et contrats

| Bloc | Entrée JSON | Sortie JSON | Statut |
|---|---|---|---|
| Ingestion | `ProjectBundle { dossier_id, documents: [{document_id, path, text}] }` | `ProjectFacts { facts: [{fact_id, text, document_id, location}], uncertainties: [] }` | Cible |
| Requêtes | `ProjectFacts` + verrou choisi | `SearchQuery { dossier_id, query, language }` | Cible |
| Recherche | `SearchRequest { query, limit, providers }` | `SearchResult[]` décrit ci-dessous | Prototype présent |
| Dédoublonnage / re-ranking | `SearchResult[]` + `SearchQuery` | `RankedSource[] { source, score, rank, method }` | Cible |
| Rédaction | `ProjectFacts` + `RankedSource[]` + extraits | `ReportDraft { sections: [{text, fact_ids, source_passage_ids}] }` | Cible |
| Vérification | `ReportDraft` + registre de sources/extraits | `CitationAudit { checks: [{passage_id, status, reason}] }` | Cible |
| Export | `ReportDraft` + `CitationAudit` + métadonnées | Markdown/DOCX + `AuditManifest` | Cible |

Les adaptateurs produisent `SearchResult` avec la date au niveau de précision disponible, puis le collecteur remplit le contrat `Source` d'EN-10. Les champs inconnus restent `None` ou vides; ils ne sont pas inventés.

Le re-ranking intervient **après** la recherche large et le dédoublonnage : il compare des candidats issus des bases au regard du verrou formulé. Il est donc utile pour prioriser les sources à examiner, alors qu'un modèle placé dans l'ingestion ou la rédaction ne mesurerait pas directement cette pertinence. Il reste expérimental : ses scores ne prouvent ni la qualité scientifique ni la validité d'une citation.

1. **Ingestion** : prend un dossier versionné, conserve le chemin de chaque pièce et produit une fiche projet structurée. Les faits extraits doivent pointer vers le document d'origine.
2. **Génération de requêtes** : part du verrou et de ses termes techniques; les requêtes générées sont inspectables et modifiables.
3. **Recherche** : après validation du profil, un nœud LangGraph par API interroge OpenAlex, Semantic Scholar, arXiv et HAL en parallèle. Les résultats sans antériorité certaine sont écartés avec leur motif. Crossref vérifie les DOI; EPO OPS est activé lorsque ses identifiants sont configurés.
4. **Dédoublonnage** : privilégie le DOI normalisé; un titre normalisé ne rapproche une notice sans DOI qu'à titre d'heuristique. Deux DOI distincts ne sont pas fusionnés sur le seul titre.
5. **Re-ranking** : compare une baseline lexicale (BM25) avec un modèle de re-ranking de paires requête-document.
6. **Rédaction** : reçoit les faits du dossier et les sources/extraits retenus. Chaque affirmation de l'état de l'art doit garder les identifiants des passages qui la soutiennent.
7. **Vérification** : contrôle identifiants/URLs et correspondance citation-extrait; une référence introuvable ou une affirmation non soutenue est signalée, jamais remplacée par une référence inventée.
8. **Export et audit** : génère le rapport et un manifeste de provenance (requêtes, résultats retenus, versions, contrôles, erreurs).

## Évaluation de la brique ML

- Constituer et annoter 400–600 paires requête-document issues de 4–5 dossiers, incluant des négatifs difficiles.
- Séparer les données **par dossier** (dossiers distincts pour entraînement, validation et test); figer le jeu de test jusqu'à l'évaluation finale.
- Comparer BM25 et re-ranking avec des métriques de classement (au minimum nDCG@10 et Recall@10), puis une ablation et une analyse d'erreurs.
- Documenter l'accord entre annotateurs et les limites de l'échantillon.
- Garder cette étape future : aucun modèle ni score d'évaluation n'est revendiqué par le présent socle.

## Erreurs et garde-fous

- Les erreurs HTTP, quotas et réponses malformées sont visibles; un fournisseur indisponible ne doit pas produire une liste de résultats vide présentée comme une recherche réussie.
- Mettre en cache les requêtes/réponses pour limiter les appels et rendre les démonstrations reproductibles.
- Les documents de démonstration sont fictifs; ne pas envoyer de données client ou de secrets à un service externe.
- Toute citation doit être vérifiable indépendamment du modèle génératif.

## Interfaces déjà présentes

Les adaptateurs, le cache, la collecte LangGraph, les Sources normalisées, le filtre d'antériorité et la vérification Crossref sont dans `src/search/` et `src/graph.py`. Les DOI inconnus ou incohérents ne sont pas transmis aux étapes de rapport. EPO OPS exige des identifiants privés et reste à valider en ligne.
