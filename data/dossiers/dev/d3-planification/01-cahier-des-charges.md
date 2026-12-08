# Dossier fictif D3 — Planification robuste d'un atelier

> Scénario entièrement synthétique, rédigé pour le projet étudiant. Aucun atelier réel n'est décrit.

## Contexte

Un atelier hypothétique partage des machines entre des ordres de fabrication. Les durées de traitement dépendent du produit et de la machine. Des pannes et retards de matière rendent fragile un planning optimisé sur des durées déterministes.

## Verrou technique allégué (à discuter)

Deux incertitudes sont distinguées :

1. Un planning calculé avec des durées déterministes reste-t-il faisable quand des pannes et retards de matière surviennent?
2. Peut-on réparer localement le planning après perturbation tout en limitant les retards extrêmes et leur concentration sur certains ordres, sans dépasser le budget de calcul?

Les compromis entre robustesse, temps de calcul et équité doivent être explicités. Ces verrous sont des questions synthétiques, pas des résultats d'atelier.

## Hypothèses et objectifs simulés

- H1 : intégrer des scénarios de perturbation dans l'optimisation réduit les retards extrêmes par rapport à une règle gloutonne.
- H2 : une stratégie de réparation locale permet de retrouver un planning faisable après une panne simulée sans recalcul complet.
- Indicateurs envisagés : retard moyen et p95, taux d'ordres à l'heure, temps de calcul et dispersion des retards entre catégories.

## Limites du dossier

Les ordres, durées, contraintes, pannes et résultats ne sont pas des données de production. Les objectifs d'équité et la définition d'un planning acceptable restent à valider.
