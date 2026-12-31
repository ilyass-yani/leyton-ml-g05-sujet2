# État du projet et reprise des travaux de Coco

Bilan du 31 décembre 2026 sur `main` au commit `1e6f5ae` (PR #99).

## Où en est le projet ?

Les contributions US-09 à US-12 sont toutes présentes dans `main`. Le [suivi des cartes](docs/avancement.md)
les indique encore **En cours**. Avant de les clôturer, vérifier les critères avec un autre membre
et consigner le résultat selon [CONTRIBUTING.md](CONTRIBUTING.md).

Sur 30 cartes, 22 sont en cours et 8 restent à faire (US-03, US-17, EN-02, EN-04 et EN-06 à EN-09).
Aucune n’est marquée terminée dans le suivi à cette date.

## Contributions de Coco

| Carte et commit | Fonctionnement actuel | Prochaine vérification |
|---|---|---|
| US-09 · `d7d3ed5` | Sous 10 sources jugées pertinentes, la recherche s’élargit au maximum deux fois. | Contrôler les faux positifs sur D1. La règle provisoire retient une source dès que deux mots-clés concordent, ou un seul si le profil n’en contient qu’un. |
| US-10 · `f7e9f9f` · PR #90 | Les 20 premières sources sont classées avec score et passage justificatif. BM25 reste le choix par défaut, BGE est disponible en option. | Attendre le scellement du jeu par EN-04 avant le fine-tuning. Comparer ensuite les modèles selon le [protocole](docs/reranker.md). |
| US-11 · `aa4c21f` · PR #91 | Les ajouts et retraits peuvent être enregistrés dans SQLite et exportés en paires d’entraînement. | Les actions de US-17 ne sont pas encore raccordées à `record_correction`. Vérifier l’export après intégration. Le réentraînement est facultatif. |
| US-12 · `af8257a` · PR #92 | Neuf gabarits structurent le [brouillon CIR](docs/trame_cir.md). Les extraits renvoient à leur passage. Les cases sans preuve affichent « à compléter par le consultant ». | Comparer la trame au modèle Leyton dès réception. Vérifier les citations paginées et les champs annuels. Les documents Word sans pagination stable restent une limite. |

## Résultats disponibles

Sur 60 requêtes de développement, avec 50 candidats en moyenne, le modèle BGE sans fine-tuning
améliore les deux métriques mais augmente fortement le temps de classement sur CPU.

| Méthode | Recall@10 | nDCG@10 | Temps moyen par requête |
|---|---:|---:|---:|
| BM25 | 0,450 | 0,337 | 0,01 s |
| BGE ONNX int8 | 0,583 | 0,439 | 85,58 s |

Ces mesures excluent le chargement du modèle et la sélection des passages. La performance sur le jeu CIR scellé reste inconnue.

## Reprendre sur la version actuelle

Depuis US-12, l’équipe a ajouté la liste des dossiers (US-15), la consultation des preuves (US-16),
l’édition et la validation (US-18), l’historique (US-19) et l’export Word (US-20).
Partir du dernier `main` sur une branche dédiée. Pour modifier le brouillon, suivre la structure commune
`build_draft` utilisée par la page web et les exports.

Les 154 tests passaient au commit US-12 `af8257a`. Ce résultat précède les intégrations suivantes.
Pour contrôler la version de travail sous PowerShell, lancer depuis la racine du dépôt les commandes suivantes.

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\ruff check src tests
git diff --check
```

Utiliser les dossiers fictifs de `data/dossiers/dev/`. Garder les exports de corrections dans
`data/private/` car ils peuvent contenir des verrous clients. Le dossier `holdout/` déjà consulté
ne peut pas servir de jeu scellé.
