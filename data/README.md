# Données de démonstration

Tous les fichiers de ce répertoire sont des dossiers de projet fictifs créés avec l'aide d'une IA. Ils ne décrivent ni une entreprise, ni un client, ni des essais ou résultats réels. Les valeurs sont inventées pour fournir des exemples structurés; elles ne constituent pas des données expérimentales.

## Répartition

| Dossier | Domaine | Usage |
|---|---|---|
| `dossiers/dev/d1-vision-industrielle/` | Inspection optique de pièces métalliques | Développement |
| `dossiers/dev/d2-composite-thermique/` | Détection de défauts dans un composite | Développement |
| `dossiers/dev/d3-planification/` | Planification robuste d'atelier | Développement |
| `dossiers/holdout/d4-additif/` | Fabrication additive et contrôle thermique | Brouillon de test, non scellé |

## Jeu français de l'alerte (US-14)

`evaluation/alertes_fr.jsonl` : 80 phrases reformulées, 4 pour chacun des 20 passages. Quinze passages sont tirés ou adaptés de D1, D2 et D3; cinq sont des résumés anglais inventés. Pour chaque passage, deux phrases restent soutenues (`soutenue: true`) et deux ne le sont plus : contradiction, chiffre, ajout, certitude ou portée changée. Le champ `jeu` sépare 8 passages de développement (`dev`, pour fixer le seuil) et 12 de mesure (`test`).

Les phrases et leurs étiquettes ont été écrites avec l'aide d'une IA. **Un membre doit les relire et corriger les étiquettes à la main** avant de citer les résultats comme une évaluation humaine.

L'IA qui les a écrites les a relues le 26/12/2026 : aucune étiquette `soutenue` changée, deux types de modification corrigés. Cette relecture ne remplace pas celle d'un membre.

## Questions techniques représentées

- **D1** : détecter les fissures sous changement conjoint de lot et d'éclairage; mesurer le compromis faux négatifs / faux rejets / latence.
- **D2** : estimer l'état interne à partir de capteurs de surface; détecter les géométries hors domaine.
- **D3** : maintenir un planning faisable sous perturbations; réparer localement sans faire dériver retards extrêmes et équité.
- **D4 (brouillon seulement)** : distinguer variation nominale et dérive; s'abstenir sur une géométrie inconnue.

Le contenu de `holdout` a déjà été rédigé et consulté au moment de créer ce dépôt; il **n'est pas un vrai jeu scellé** et ne doit pas être revendiqué comme test jamais vu. Ne l'utilisez pas pour l'entraînement; remplacez-le après le gel du pipeline par un jeu préparé par un membre non impliqué dans le développement, puis protégez son accès et notez son empreinte/version. Le simple fait de le ranger dans ce dossier ne fournit aucune isolation technique.

D1 est en Word et en PDF, comme les documents d'un client, avec le 3 mars 2025 comme date de début fictive : il peut être déposé dans l'application. D2 et D3 sont encore en Markdown/TXT, sans date de début; l'équipe doit encore effectuer une relecture croisée et enrichir les formats internes si le test d'ingestion l'exige. Avant de produire ou publier un jeu d'annotation, relire les dossiers, corriger les incohérences, et ajouter la provenance, la licence et la date de récupération à chaque source externe. Aucun article ou résultat scientifique réel n'est cité dans ces dossiers.
