# Contribuer

## Changements

- Créer une branche courte par sujet, par exemple `docs/phase-0-1` ou `search/cache`.
- Utiliser des messages de commit explicites au format `domaine: verbe`, par exemple `search: ajoute le cache disque`.
- Demander une relecture croisée avant fusion dans `main`; ne pas pousser directement sur `main` si les protections du dépôt l'interdisent.
- Ajouter ou mettre à jour des tests hors ligne pour tout comportement modifié.
- Mettre à jour le README ou la documentation directement liée au changement.

## Données et secrets

- Ne jamais committer de clé, fichier `.env`, donnée client réelle ou fichier volumineux non autorisé.
- N'utiliser que les dossiers fictifs de `data/dossiers/dev/` pendant le développement.
- Le dossier `data/dossiers/holdout/` actuel est un brouillon déjà consulté, pas un jeu scellé.
- Déclarer les usages d'IA et les vérifications faites dans `docs/usage_ia.md`.

## Vérification minimale

```powershell
python -m unittest discover -s tests -v
git diff --check
```
