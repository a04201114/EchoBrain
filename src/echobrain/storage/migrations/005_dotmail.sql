BEGIN IMMEDIATE;
ALTER TABLE dm_route ADD COLUMN automatic INTEGER NOT NULL DEFAULT 0;
-- An older DM workspace without a known channel must never turn into mail.
INSERT OR IGNORE INTO dm_route(owner,channel,mode,since)
    SELECT thread,0,'off',0 FROM workspace WHERE guild=0;

CREATE TABLE mail_exchange (
    account TEXT NOT NULL,
    discord_message_id INTEGER NOT NULL,
    subject TEXT NOT NULL,
    email_message_id TEXT,
    updated_at INTEGER NOT NULL,
    outgoing INTEGER NOT NULL,
    PRIMARY KEY(account,discord_message_id)
);
CREATE INDEX mail_recent ON mail_exchange(account,updated_at);
CREATE INDEX mail_by_id ON mail_exchange(account,email_message_id);
INSERT OR IGNORE INTO mail_exchange
    SELECT account,message,subject,mid,stamp,0 FROM outbox WHERE message IS NOT NULL;
-- Commit the reply target and delivery receipt together, also for reminders.
CREATE TRIGGER mail_delivered AFTER UPDATE OF message ON outbox
WHEN new.message IS NOT NULL BEGIN
    INSERT OR IGNORE INTO mail_exchange
        VALUES(new.account,new.message,new.subject,new.mid,unixepoch(),0);
END;

PRAGMA user_version=5;
COMMIT;
