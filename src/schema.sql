-- Base SQLite unique de l'application (EN-10).
-- Le même fichier contient les tables `checkpoints` et `writes`, créées par le checkpointer
-- LangGraph : profil, sources, rapport, étape en cours et versions y sont, pas ici.
-- Les fichiers PDF et DOCX restent sur le disque.
-- Dates en ISO 8601 UTC. À chaque connexion : PRAGMA foreign_keys = ON.

CREATE TABLE IF NOT EXISTS dossiers (
    id         TEXT PRIMARY KEY NOT NULL,  -- aussi le `thread_id` LangGraph
    client     TEXT NOT NULL CHECK (trim(client) <> ''),
    cree_le    TEXT NOT NULL,
    envoye_le  TEXT,                       -- NULL : le client peut encore déposer
    valide_le  TEXT                        -- NULL : rapport non validé par le consultant
) STRICT;

CREATE TABLE IF NOT EXISTS documents (
    dossier_id   TEXT NOT NULL REFERENCES dossiers (id),
    nom          TEXT NOT NULL,
    pages_vides  TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(pages_vides)),  -- numéros, en JSON
    confirme     INTEGER NOT NULL DEFAULT 0 CHECK (confirme IN (0, 1)),       -- par le client
    PRIMARY KEY (dossier_id, nom)
) STRICT;

CREATE TABLE IF NOT EXISTS corrections (
    id          INTEGER PRIMARY KEY,
    dossier_id  TEXT NOT NULL REFERENCES dossiers (id),
    source      TEXT NOT NULL CHECK (json_valid(source)),  -- copie de la Source, en JSON
    action      TEXT NOT NULL CHECK (action IN ('retrait', 'ajout')),
    faite_le    TEXT NOT NULL
) STRICT;

-- Points de différence possibles (US-13) : ce que le consultant a saisi pour chaque notion du client.
CREATE TABLE IF NOT EXISTS points_difference (
    dossier_id  TEXT NOT NULL REFERENCES dossiers (id),
    notion      TEXT NOT NULL,  -- mot-clé du client, tel que dans le profil validé
    anglais     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(anglais)),  -- équivalents saisis, en JSON
    choix       TEXT CHECK (choix IN ('confirme', 'rejete', 'a_reconfirmer')),  -- NULL : pas de choix
    PRIMARY KEY (dossier_id, notion)
) STRICT;
