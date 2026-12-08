# Dossier fictif D1 — Inspection optique de pièces métalliques

> Scénario entièrement synthétique, rédigé pour le projet étudiant. Aucune société ni donnée industrielle réelle.

## Contexte

Une ligne hypothétique usine des pièces métalliques dont la surface est inspectée par caméra. Les images varient selon le lot, l'orientation de la pièce et l'éclairage. L'équipe veut repérer des microfissures sans arrêter la ligne pour recalibrer l'éclairage après chaque changement de lot.

## Verrou technique allégué (à discuter)

Deux incertitudes sont distinguées :

1. Les reflets saturés ressemblent localement à des fissures et masquent parfois de vrais défauts; la robustesse de détection sous changement conjoint de lot et d'éclairage reste à établir.
2. Une normalisation ou augmentation qui améliore le rappel peut aussi amplifier les faux rejets ou supprimer les fissures peu contrastées; ce compromis sous contrainte de latence reste à mesurer.

Une segmentation réglée sur un lot se dégrade sur un autre. Les verrous sont des hypothèses de travail, pas des résultats établis.

## Hypothèses et objectifs simulés

- H1 : une normalisation locale de l'éclairage réduit les faux positifs sur les reflets sans supprimer les fissures peu contrastées.
- H2 : un apprentissage tenant compte du lot améliore le rappel sur les lots non vus, sans dépasser 40 ms par image sur le matériel cible simulé.
- Indicateurs envisagés : rappel par type de défaut, précision, faux rejets par millier de pièces, latence p95 et variation entre lots.

## Limites du dossier

Aucun jeu d'images, résultat chiffré, modèle ni matériel réel n'est fourni. Les essais et valeurs devront être explicitement ajoutés comme synthétiques ou issus d'une expérience autorisée.
