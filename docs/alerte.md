# Alerte sur les phrases reformulées (US-14)

## Ce que l'alerte compare

Les phrases du brouillon sont copiées mot pour mot de leur passage : les comparer entre eux ne déclencherait presque
jamais d'alerte. L'outil compare donc une **phrase reformulée par le consultant** au **passage d'origine** de la phrase.

Dans la page du brouillon, le consultant choisit une phrase, écrit sa reformulation à droite, puis lit le résultat
sous la phrase :

| Résultat | Quand |
|---|---|
| Alerte | le modèle juge que le passage ne soutient pas assez la reformulation (score sous le seuil) |
| Aucune alerte | score au-dessus du seuil; l'écran rappelle que l'outil peut se tromper |
| Phrase inchangée | le texte est celui du brouillon, sans appel au modèle |
| **Vérification non faite** | modèle absent ou en panne, ou textes trop longs (plus de 512 tokens) |

L'essai n'est pas enregistré : modifier le rapport relève d'US-18, qui pourra appeler la même fonction (`check` dans
`src/verification/alerte.py`).

## Modèle

Un modèle NLI juge si un texte en implique un autre. Ici : le passage soutient-il la phrase ? Le score est la
probabilité de « soutenue », entre 0 et 1. Une phrase contredite et une phrase simplement absente du passage donnent la
même alerte.

Modèle retenu : `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`, **sans fine-tuning**, en ONNX int8 sur CPU
(environ 340 Mo). Il compare une phrase française à un passage français ou anglais. Sur l'ordinateur de test :
1 seconde de chargement, puis 30 ms pour un passage court.

### Installer le modèle

Le modèle n'est jamais dans le dépôt : `models/` est ignoré par Git. L'application lit `model.onnx`, `tokenizer.json` et
`seuil.json` dans `models/alerte/`. Pour les créer, sans GPU (mais avec `requirements-ml.txt`) :

```bash
pip install -r requirements-ml.txt
python -m src.verification.train --epochs 0 --out models/alerte   # télécharge et exporte le modèle de départ
python -m src.verification.measure models/alerte                  # télécharge SciFact et écrit seuil.json
```

On peut aussi copier le dossier `models/alerte/` d'un autre membre.

### Entraîner sur SciFact

Avec un GPU de 8 Go, environ 3 minutes :

```bash
python -m src.verification.train --epochs 3 --out models/alerte-scifact
python -m src.verification.measure models/alerte-scifact
python -m src.verification.measure models/alerte-scifact --test   # mesure finale, une seule fois
```

## Données

| Jeu | Entraînement | Développement (choix et seuil) | Mesure |
|---|---:|---:|---:|
| SciFact, anglais | 930 paires | 138 paires | 340 paires |
| Phrases reformulées, français | aucune | 32 paires (8 passages) | 48 paires (12 passages) |

- **SciFact** : affirmations scientifiques et résumés d'articles, surtout en biomédecine. Les réponses du test officiel
  ne sont pas publiées : le `dev` officiel sert de mesure, et notre développement est pris dans le `train` officiel.
  Des résumés sont communs aux deux fichiers officiels : ces affirmations sont retirées de l'entraînement et du
  développement. Aucun résumé n'est dans deux jeux.
- À l'entraînement, chaque affirmation est vue avec le résumé entier et avec quelques phrases seulement, car les passages
  de l'application sont courts.
- **Jeu français** : `data/evaluation/alertes_fr.jsonl`, décrit dans [data/README.md](../data/README.md). Il a été écrit
  avec l'aide d'une IA. **Un membre doit encore relire et corriger les étiquettes à la main.**
- Les paires trop longues pour le modèle (74 sur 340 dans la mesure SciFact) sont comptées à part, comme
  « vérification non faite » dans l'application.

## Résultats du 26/12/2026

Le seuil est commun aux deux langues : celui qui donne la meilleure moyenne des deux F1 sur les données de développement.
Le modèle est choisi avec ce même chiffre, avant la mesure finale. Intervalles de confiance à 95 % entre crochets
(bootstrap).

**Développement**

| Modèle | Seuil | F1 SciFact | F1 français | Moyenne |
|---|---:|---:|---:|---:|
| **Sans fine-tuning (retenu)** | 0,324 | 0,83 | 0,93 | **0,882** |
| SciFact, 1 époque | 0,330 | 0,83 | 0,83 | 0,828 |
| SciFact, 3 époques | 0,722 | 0,85 | 0,90 | 0,876 |
| SciFact, 5 époques | 0,623 | 0,84 | 0,84 | 0,840 |

**Mesure finale, sur les données séparées**

| Modèle | Données | Précision des alertes | Rappel des alertes | F1 |
|---|---|---|---|---:|
| **Sans fine-tuning (retenu)** | SciFact | 0,76 [0,70 ; 0,82] | 0,83 [0,77 ; 0,89] | 0,80 |
| | Français | 0,81 [0,62 ; 0,95] | 0,71 [0,54 ; 0,88] | 0,76 |
| SciFact, 3 époques | SciFact | 0,73 [0,66 ; 0,78] | 0,92 [0,87 ; 0,96] | 0,81 |
| | Français | 0,79 [0,62 ; 0,96] | 0,79 [0,62 ; 0,96] | 0,79 |

Pour comparer : signaler toutes les phrases donnerait une précision de 0,63 sur SciFact et de 0,50 en français.

**Le fine-tuning sur SciFact n'apporte pas de gain démontré.** Il fait un peu moins bien sur le développement et un peu
mieux sur la mesure finale, avec des écarts de F1 moyen inférieurs à 0,03 : c'est trop peu pour ces effectifs. Le choix
fait sur le développement est gardé : changer de modèle après avoir vu la mesure finale la fausserait.

## Limites

- Sur les 24 phrases françaises non soutenues de la mesure, **7 passent sans alerte**. Trois transforment une question
  ouverte ou une hypothèse en résultat acquis (« les mesures de surface permettent d'estimer… »). C'est l'erreur la plus
  gênante dans un dossier CIR : « aucune alerte » ne veut pas dire « phrase exacte ».
- Sur les 24 phrases françaises correctes, 4 déclenchent une alerte inutile.
- Les étiquettes françaises n'ont pas d'annotation humaine. Trois phrases de la mesure se discutent (`p10-1`, `p14-1`,
  `p14-2`) : elles écrivent au présent une consigne du protocole, comme si c'était fait. Si on les juge non soutenues, la
  précision passe de 0,81 à 0,86 et le rappel de 0,71 à 0,67.
- Le jeu français est petit : ses intervalles sont larges, et plusieurs phrases partagent un passage. Il vient de
  dossiers fictifs, pas de vraies reformulations de consultants.
- SciFact est en anglais et en biomédecine, loin des dossiers CIR.
- Un seul entraînement par durée, avec une seule graine.
- Les modèles de départ avaient été essayés une fois sur les 340 paires du `dev` officiel de SciFact avant le découpage
  ci-dessus. Aucun réglage n'en vient, mais ces paires n'étaient pas tout à fait inconnues.

## ALCE et l'alerte ne mesurent pas la même chose

| | ALCE | Précision et rappel des alertes |
|---|---|---|
| Ce qui est jugé | les **citations d'un texte généré** | le **détecteur** lui-même |
| Qui juge | un modèle NLI, supposé juste | des étiquettes connues d'avance |
| Rappel | part des phrases entièrement soutenues par leurs citations | part des phrases non soutenues que l'outil signale |
| Précision | part des citations utiles à leur phrase | part des alertes qui sont justifiées |

ALCE se sert d'un modèle NLI pour noter un texte. Ici, c'est ce modèle NLI que l'on note. Un bon score ALCE ne dit donc
rien de la fiabilité des alertes, et l'inverse non plus. Le critère de la carte a été corrigé dans ce sens.
Source : Gao et al., 2023, [arXiv 2305.14627](https://arxiv.org/abs/2305.14627), section 3.3.

## Licences, vérifiées le 26/12/2026

- **SciFact** : annotations CC BY 4.0, résumés ODC-By 1.0, d'après le `LICENSE.md` du
  [dépôt officiel](https://github.com/allenai/scifact). La page Hugging Face du jeu indique encore CC BY-NC 2.0. Le script
  prend l'archive officielle, dont l'empreinte est vérifiée. Citer Wadden et al., 2020.
- **Modèle** : MIT, d'après sa [page](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7).
  Il a été entraîné sur des jeux NLI traduits et sur la partie validation de XNLI, dont le
  [dépôt](https://github.com/facebookresearch/XNLI) porte une licence CC BY-NC 4.0 (pas d'usage commercial). La page du
  jeu traduit n'indique pas de licence. Pour ce prototype étudiant, cela convient; **avant un usage commercial, Leyton
  doit faire vérifier ce point.**
- Ni les données ni le modèle ne sont copiés dans le dépôt.
