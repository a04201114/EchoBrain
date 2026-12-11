BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS languages (
    scope TEXT CHECK (scope IN ('user','guild')) NOT NULL,
    subject INTEGER NOT NULL,
    locale TEXT CHECK (locale IN ('zh-TW','en-US','ja')) NOT NULL,
    PRIMARY KEY(scope, subject)
);
CREATE TABLE IF NOT EXISTS playlists (
    guild INTEGER NOT NULL,
    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 32),
    tracks BLOB NOT NULL CHECK(length(tracks) <= 96000),
    PRIMARY KEY(guild,name)
);
PRAGMA user_version=1;
COMMIT;
