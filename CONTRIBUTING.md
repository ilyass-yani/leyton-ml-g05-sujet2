# Contribuer

## Avancer une carte

Le backlog est dans `docs/plan/issues.tex`, l'état de chaque carte dans `docs/avancement.md`.

1. **Valider la carte avant de coder** : relire ses critères d'acceptation et ses tâches, les corriger si besoin,
   puis passer son statut à **Validée** dans `docs/avancement.md`.
2. **Une branche par tâche**, partie de `main` à jour (`domaine/tache`, par exemple `ml/fine-tuning`).
3. **Coder avec les tests** hors ligne du nouveau comportement.
4. **Dans la même PR** : mettre à jour la ligne de la carte (**En cours** ou **Terminée**, date, PR) et ajouter
   une ligne au journal de `docs/avancement.md`.
5. **Relecture par un autre membre** avant la fusion. Une carte est **Terminée** quand toutes ses tâches sont
   fusionnées et ses critères vérifiés devant un autre membre.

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
