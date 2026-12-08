# Cadrage — Sujet 2 : rapports techniques justificatifs

## Besoin reformulé

À partir d'un dossier de projet fictif contenant des documents internes, le prototype doit aider à préparer un rapport technique argumenté : comprendre le projet et son verrou scientifique ou technique, rechercher des travaux comparables, sélectionner des sources pertinentes, puis rédiger des sections traçables. Toute affirmation issue d'une source externe doit pouvoir être reliée à une référence réelle et à un passage précis de cette source. La bibliographie est construite à partir des métadonnées des sources, pas inventée par un modèle de langage.

Le résultat est une aide à la préparation d'un dossier, pas une conclusion juridique sur l'éligibilité au CIR ou au CII. Une personne qualifiée doit vérifier l'interprétation, les faits et les références.

Dans le parcours CIR/CII, les travaux sont décrits et documentés par l'entreprise, puis le dossier justificatif doit permettre d'examiner les activités déclarées en cas de contrôle. Le rapport technique relie le contexte, l'état de l'art, le verrou, la démarche suivie et les éléments probants. Le CIR et le CII ont des périmètres et conditions distincts; ce prototype ne les fusionne pas et n'évalue pas leur éligibilité.

## Parcours métier retenu

1. **Comprendre le dossier** : inventorier les pièces, extraire les faits, les dates, les hypothèses, les essais et les résultats; séparer les éléments établis des questions à clarifier.
2. **Formuler le verrou** : décrire l'incertitude technique/scientifique et ce qui n'était pas résolu par les connaissances ou méthodes accessibles au démarrage.
3. **Documenter la démarche** : relier hypothèses, protocoles, essais, résultats et décisions. Ne pas transformer une activité courante d'ingénierie en R&D par simple reformulation.
4. **Rechercher l'état de l'art** : transformer le verrou en requêtes, interroger plusieurs sources, dédoublonner et conserver les métadonnées et les passages pertinents.
5. **Comparer et rédiger** : expliquer les ressemblances et différences avec les travaux trouvés, en distinguant les faits du dossier, les faits des sources et les analyses.
6. **Vérifier et exporter** : contrôler l'existence des références et le support textuel des citations; produire un rapport lisible avec un journal d'audit.

## Vocabulaire de travail

Le BOFiP s'appuie sur le Manuel de Frascati pour décrire les activités de recherche et développement. Pour ce prototype, les critères de nouveauté, d'incertitude, de créativité, de démarche systématique et de transférabilité/reproductibilité servent de grille de questions, pas de test automatique d'éligibilité.

- **CIR** : crédit d'impôt recherche; les opérations et conditions applicables doivent être vérifiées au regard des textes en vigueur.
- **CII** : crédit d'impôt innovation; son champ et ses conditions sont distincts du CIR et ne sont pas évalués par ce prototype.
- **Verrou** : incertitude scientifique ou technique identifiée, formulée avec son contexte et ses limites.
- **Démarche expérimentale** : hypothèses, protocoles, observations, résultats et itérations consignés de façon vérifiable.
- **État de l'art** : connaissances et solutions accessibles pertinentes au regard du verrou, examinées et comparées; une liste de références seule ne suffit pas.

Ces définitions constituent un cadrage pédagogique. Le groupe doit relire les sources officielles et faire valider le vocabulaire métier avant de présenter une conclusion sur un cas.
Le [glossaire détaillé](glossaire.md) complète ces termes.

## Périmètre du prototype

**Inclus**

- Ingestion de dossiers projet synthétiques et structurés.
- Recherche de références via OpenAlex, Crossref, Semantic Scholar et arXiv.
- Normalisation des métadonnées et conservation de l'identifiant/source d'origine.
- Classement des candidats (baseline puis re-ranking évalué séparément).
- Rédaction section par section avec liens vers les éléments justificatifs.
- Vérification automatisée des références et de la présence d'un passage justificatif.
- Export Markdown/DOCX et comparaison avec une rédaction manuelle.

**Hors périmètre**

- Décision automatique d'éligibilité CIR/CII, conseil fiscal ou juridique.
- Génération de références bibliographiques sans métadonnées vérifiables.
- Utilisation de documents clients réels dans le dépôt ou les tests.
- Présentation d'une similarité sémantique comme preuve de validité ou de pertinence scientifique.

## Critères d'acceptation du projet

- Un membre extérieur comprend l'objectif, les entrées, les sorties et les limites en lisant le README.
- Chaque résultat de recherche conserve son fournisseur, son identifiant, son URL et ses métadonnées disponibles.
- Les citations produites renvoient à une source réellement récupérée et à un extrait contrôlable; les affirmations sans support sont signalées ou écartées.
- Le re-ranking est évalué contre une baseline sur des paires annotées, avec séparation des jeux par dossier pour éviter la fuite de données.
- Une comparaison avec un rapport manuel utilise une grille annoncée et les mêmes dossiers.
- Les données utilisées sont fictives ou explicitement autorisées et revues avant publication.

## Références métier

- [BOFiP — définition des activités de recherche et développement éligibles](https://bofip.impots.gouv.fr/bofip/6486-PGP.html/identifiant=BOI-BIC-RICI-10-10-10-20-20210713) — consulter la version et les textes en vigueur au moment de l'analyse.
- [OCDE — Manuel de Frascati 2015](https://doi.org/10.1787/9789264257252-fr).

Accès consulté pour préparer le cadrage le 28 novembre 2026. Vérifier les mises à jour avant toute utilisation métier.

## Relecture de l'équipe

À compléter après lecture individuelle et atelier collectif :

- [ ] Nom :
- [ ] Nom :
- [ ] Nom :
- [ ] Validation encadrant / Leyton : à planifier
