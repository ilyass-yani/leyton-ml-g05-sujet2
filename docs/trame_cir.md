# Brouillon CIR 2025 par opération de R&D

La trame suit la [fiche descriptive de l’annexe II du guide du ministère](https://www.enseignementsup-recherche.gouv.fr/sites/default/files/2025-10/guide-du-cir-2025-38191.pdf#page=73).
Elle couvre une opération. Le dossier administratif et les tableaux financiers restent hors de cette fiche.
Le groupe doit encore confronter les gabarits au modèle Leyton. Le consultant vérifie les limites
d’une page pour le résumé et de dix pages pour la fiche avant diffusion.

## Ordre et contenu

Les noms correspondent aux fichiers Jinja2 de `src/generation/trame/`. Chaque ligne indique les cases
dans leur ordre d’affichage. « Manuel » signifie que le profil actuel ne fournit pas de preuve exploitable.

| Gabarit | Données et ordre |
|---|---|
| operation | Identifiant de l’opération, années déclarées, début, fin éventuelle et heures par année. Saisie manuelle. Le numéro du dossier et la date de début du projet ne prouvent pas ceux de l’opération. |
| resume | Premier extrait de chaque case dans l’ordre état de l’art, objectif, verrou, hypothèse testée, résultat puis transférabilité (manuelle). |
| contexte | État technique initial puis objectif du profil client. Partie commune. |
| verrou | Extraits des sources retenues par rang, verrous puis incertitudes du client. Partie commune. L’analyse critique reste à rédiger. |
| demarche | Hypothèses testées dans l’ordre du profil. Exclure les simples propositions. Le consultant complète les étapes et leur chronologie. |
| resultats | Résultats d’essais, puis connaissances nouvelles et transférabilité à documenter manuellement. |
| indicateurs | Publications, brevets et collaborations du client avec justificatifs. Manuel. Les références trouvées ne sont pas des productions du client. |
| personnel | Nom, diplôme, fonction, contribution et temps déclaré. Manuel. |
| partenaires | Rôle des partenaires puis travaux confiés aux sous-traitants. Manuel. |

Pour une opération pluriannuelle, le consultant répartit les extraits par exercice et complète
les rubriques annuelles. Le profil ne permet pas de déduire l’année d’un essai.

## Preuves et cases vides

- Un extrait client doit figurer mot pour mot dans le passage référencé. Identifiant de document,
  passage, position et page doivent concorder. Sans pagination stable, notamment en Word, la case
  reste à compléter. Une modification libre du consultant ne devient jamais une citation.
- Seules les sources retenues après filtrage et classement alimentent l’état de l’art. Pour chacune,
  BM25 classe les passages du résumé (à défaut, le titre) sur les verrous, l’objectif et les mots-clés.
  En mode BGE, le modèle US-10 départage les trois premiers. Le premier passage est cité.
- Chaque phrase de fond est un `ReportSentence` avec `source_id` et `passage_id`.
  Les libellés, métadonnées, avertissements et références bibliographiques sont séparés des extraits.
- Une case sans preuve est une liste vide. Seul l’affichage écrit exactement « à compléter par le consultant ».
  Aucune phrase de remplacement ne figure dans les données.
- La validation du profil lance la recherche puis produit le brouillon dans la vue consultant.
  Rouvrir le profil efface le brouillon. La CLI utilise les mêmes gabarits pour Markdown et Word.
- La page web, le Markdown et le Word lisent la même structure, construite par `build_draft` à partir des
  gabarits : rubrique, case, phrases avec leur passage (US-16).
