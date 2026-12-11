BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS dm_route (
    owner INTEGER PRIMARY KEY,
    channel INTEGER NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('off','ai','mail')),
    account TEXT,
    since INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS pause_dm_ai AFTER INSERT ON dm_route
WHEN new.mode != 'ai' BEGIN
    UPDATE workspace SET archived=1 WHERE guild=0 AND thread=new.owner;
END;
CREATE TABLE IF NOT EXISTS dm_claim (event INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO dm_claim SELECT event FROM sent;
CREATE TABLE IF NOT EXISTS note_embedding (
    id INTEGER PRIMARY KEY,
    model TEXT NOT NULL,
    vector BLOB NOT NULL
);
CREATE TRIGGER IF NOT EXISTS invalidate_embedding AFTER UPDATE ON note BEGIN
    DELETE FROM note_embedding WHERE id=old.id;
END;
CREATE TRIGGER IF NOT EXISTS delete_embedding AFTER DELETE ON note BEGIN
    DELETE FROM note_embedding WHERE id=old.id;
END;
PRAGMA user_version=3;
COMMIT;
