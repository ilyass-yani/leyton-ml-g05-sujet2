# Classement des sources (US-10)

Le consultant voit d'abord les 20 sources les plus proches du verrou, chacune avec son score et la phrase de son
résumé qui le justifie (le titre s'il n'y a pas de résumé). Les autres sources restent visibles, repliées en dessous.

## Deux classements au choix

| Méthode | Application (`RERANKER`) | CLI (`--reranker`) | Score |
|---|---|---|---|
| BM25, référence figée (par défaut) | `bm25` ou vide | `bm25` | mots en commun, sans maximum |
| `BAAI/bge-reranker-v2-m3`, ONNX int8 sur CPU | `bge` | `bge` | 0 à 1 |

BM25 reste le choix par défaut tant que le reranker n'a pas fait mieux sur le jeu scellé. Si le modèle est absent ou
abîmé, l'application classe avec BM25 et l'écrit à l'écran ; le CLI s'arrête avant la recherche.

**Entrée du reranker, figée avant l'entraînement** (`ranking_query` et `source_text` dans `src/search/rerank.py`) :
côté projet, les verrous validés puis les mots-clés français et anglais (256 tokens au plus) ; côté source, le titre
puis le résumé (512 tokens au plus pour le tout). BM25 garde la requête de la phase 2.

## Installer un modèle

Le modèle (environ 550 Mo) n'est jamais dans le dépôt : `models/` est ignoré par Git. L'application lit
`models/reranker/model.onnx` et `models/reranker/tokenizer.json`. Ces deux fichiers viennent du script `src.training.finetune`.

## Entraîner sur Colab ou Kaggle

**Ne pas lancer l'entraînement avant que le jeu d'évaluation soit scellé (EN-04).** Mesurer d'abord le modèle sans
fine-tuning sur le dossier pilote ; si l'écart de domaine est trop grand, ajouter des paires en français tirées de HAL
(pas encore écrit).

Avec un GPU T4 activé, depuis la racine du dépôt cloné :

```bash
pip install -r requirements-ml.txt
python -m src.training.build_pairs --out data/processed/reranker
python -m src.training.finetune --epochs 0 --out models/reranker-base      # sans fine-tuning
python -m src.training.finetune --train data/processed/reranker/train.jsonl --out models/reranker
python -m src.evaluation.compare data/processed/reranker/dev.jsonl --sample 30 \
    --model models/reranker-base --model models/reranker
```

Télécharger ensuite `models/reranker/` sur chaque ordinateur.

### Données

- **LitSearch** : questions de recherche et articles attendus (informatique, en anglais).
- **unarXive_citrec** (CC BY-SA 4.0) : phrase qui cite un article → article cité, 3 000 phrases par défaut. Le jeu ne
  donne que l'identifiant OpenAlex : titre et résumé viennent de l'API, 30 appels, gardés en cache.
- Négatifs difficiles : les 4 premiers résultats BM25 non pertinents. Certains sont peut-être pertinents sans être
  annotés : c'est une limite de ces jeux.
- 10 % des articles pertinents vont dans `dev.jsonl` ; ils ne servent jamais à l'entraînement, même comme négatifs.
- Versions des jeux et du modèle de départ figées dans les scripts. Les données restent hors du dépôt.

### Corrections des consultants (US-11)

Chaque retrait ou ajout de source est gardé dans la table `corrections` (`record_correction` dans
`src/app/dossiers.py`, à appeler depuis les actions de US-17). Export, sur l'ordinateur qui a la base :

```bash
python -m src.training.export_corrections --out data/private/corrections.jsonl
```

- Une source ajoutée est un texte pertinent, une source retirée un négatif ; seule la dernière décision compte.
- S'il n'y a que des retraits, les sources les mieux classées et laissées en place servent de textes pertinents. S'il
  n'y a que des ajouts, les sources hors des 20 premières servent de négatifs. Personne ne les a jugées : signal faible.
- La requête est celle du profil actuel, même s'il a été modifié après la correction.
- **Le fichier contient les verrous des clients** : ne pas l'envoyer sur Colab ou Kaggle, sauf dossiers fictifs.
- Ne pas exporter un dossier qui sert aussi à mesurer (dossier pilote, jeu scellé).

Pour réentraîner, ajouter ces lignes à celles de `train.jsonl`, relancer `finetune` avec un autre `--out`, puis comparer
l'ancien et le nouveau modèle avec deux `--model` (voir « Mesurer »). Pas encore fait : il faut de vraies corrections.

## Mesurer

`src/evaluation/compare.py` donne Recall@10, nDCG@10, l'écart avec un intervalle de confiance à 95 % et le temps par
dossier. Une ligne JSON par dossier : `id`, `profile` (ou `query`), `sources` (les candidats) et `relevant` (les
identifiants attendus). C'est le format à produire pour le dossier pilote et le jeu scellé (EN-04).

**Le jeu scellé se mesure une seule fois**, quand le modèle est choisi, et le résultat est noté ci-dessous tel quel,
même s'il est négatif.

## Résultats

### Développement du 25/12/2026

Sur les 246 requêtes de développement (50 LitSearch et 196 unarXive), le script a tiré
60 requêtes avec la graine 0, soit 50 candidats en moyenne par requête.

| Classement | Recall@10 | nDCG@10 | Temps moyen de classement sur CPU |
|---|---:|---:|---:|
| BM25 | 0,450 | 0,337 | 0,01 s |
| BGE sans fine-tuning, ONNX int8 | 0,583 | 0,439 | 85,58 s |

BGE gagne 13,3 points de Recall@10 (IC à 95 % de +3,3 à +23,3) et 10,1 points de nDCG@10
(IC à 95 % de +0,9 à +20,3). Les écarts sont calculés avant arrondi par requête, avec bootstrap.
Le temps exclut le chargement du modèle et la sélection des passages.

Pour reproduire le tirage sur le même fichier de développement avec le modèle de base :

```bash
python -m src.evaluation.compare data/processed/reranker/dev.jsonl --sample 60 --model models/reranker-base
```

Ces requêtes bibliographiques ne permettent pas de conclure sur les dossiers CIR.
BM25 reste actif par défaut. La mesure finale sur le jeu scellé reste à faire.

### Temps sur le dossier fictif D1 le 26/12/2026

Avec le profil extrait de D1 et 18 sources OpenAlex en cache, un essai CPU séparé prend
1,7 s pour charger BGE, 9,1 s pour classer les sources et 22,0 s pour sélectionner les passages.
Le total de 32,8 s exclut la collecte et l’extraction du profil. Les candidats diffèrent de ceux
du tableau. Sans annotations de pertinence, cet essai mesure uniquement le temps.
