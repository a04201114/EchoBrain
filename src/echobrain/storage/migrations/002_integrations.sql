BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS workspace (
    guild INTEGER, thread INTEGER, creator INTEGER NOT NULL, model TEXT NOT NULL,
    persona TEXT NOT NULL DEFAULT '', card INTEGER, archived INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(guild, thread)
);
CREATE TABLE IF NOT EXISTS turn (
    id INTEGER PRIMARY KEY, guild INTEGER NOT NULL, thread INTEGER NOT NULL,
    prompt TEXT NOT NULL, versions TEXT NOT NULL, current INTEGER NOT NULL,
    messages TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS conversation ON turn(guild, thread, id);
CREATE TABLE IF NOT EXISTS note (
    id INTEGER PRIMARY KEY, guild INTEGER NOT NULL, channel INTEGER NOT NULL,
    body TEXT NOT NULL, tokens TEXT NOT NULL, vector BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS inbox ON note(guild, channel);
CREATE VIRTUAL TABLE IF NOT EXISTS note_fts USING fts5(tokens);
CREATE TRIGGER IF NOT EXISTS note_create AFTER INSERT ON note BEGIN
    INSERT INTO note_fts(rowid,tokens) VALUES(new.id,new.tokens);
END;
CREATE TRIGGER IF NOT EXISTS note_edit AFTER UPDATE ON note BEGIN
    UPDATE note_fts SET tokens=new.tokens WHERE rowid=new.id;
END;
CREATE TRIGGER IF NOT EXISTS note_delete AFTER DELETE ON note BEGIN
    DELETE FROM note_fts WHERE rowid=old.id;
END;
CREATE TABLE IF NOT EXISTS sent (
    account TEXT, event INTEGER, PRIMARY KEY(account,event)
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY, account TEXT NOT NULL, uid TEXT NOT NULL, mid TEXT,
    subject TEXT NOT NULL, body TEXT NOT NULL, stamp INTEGER NOT NULL,
    due INTEGER, attempts INTEGER DEFAULT 0, message INTEGER, done INTEGER DEFAULT 0,
    UNIQUE(account,uid), UNIQUE(account,mid)
);
CREATE INDEX IF NOT EXISTS reminders ON outbox(account,due);
CREATE TABLE IF NOT EXISTS mailbox (account TEXT PRIMARY KEY, cursor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
    at INTEGER DEFAULT (unixepoch()), operation TEXT NOT NULL, status TEXT NOT NULL
);
PRAGMA user_version=2;
COMMIT;
