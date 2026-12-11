BEGIN IMMEDIATE;
CREATE TABLE binding (
    guild INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('inbox','music','orca','ai')),
    -- One destination per guild except for independent AI channels.
    slot INTEGER NOT NULL DEFAULT 0,
    channel INTEGER,
    voice INTEGER,
    owner INTEGER,
    model TEXT,
    persona TEXT NOT NULL DEFAULT '',
    auto_chat INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(guild,kind,slot),
    UNIQUE(guild,channel),
    CHECK((kind='ai' AND slot=channel AND model IS NOT NULL) OR (kind!='ai' AND slot=0))
);
ALTER TABLE turn ADD COLUMN shared INTEGER NOT NULL DEFAULT 0;
PRAGMA user_version=4;
COMMIT;
