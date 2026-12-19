BEGIN IMMEDIATE;
-- Commit Discord's acknowledgement before attempting the outbox update.
CREATE TABLE mail_receipt (
    outbox_id INTEGER PRIMARY KEY REFERENCES outbox(id),
    message INTEGER NOT NULL,
    delivered_at INTEGER NOT NULL
);

DROP TRIGGER mail_delivered;
CREATE TRIGGER mail_delivered AFTER UPDATE OF message ON outbox
WHEN new.message IS NOT NULL BEGIN
    INSERT OR IGNORE INTO mail_exchange
        VALUES(new.account,new.message,new.subject,new.mid,
               COALESCE((SELECT delivered_at FROM mail_receipt WHERE outbox_id=new.id),
                        unixepoch()),0);
    -- Only retire the receipt together with the completed outbox and mapping.
    DELETE FROM mail_receipt WHERE outbox_id=new.id AND message=new.message;
END;
PRAGMA user_version=6;
COMMIT;
