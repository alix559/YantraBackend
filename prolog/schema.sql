-- Tariff rules. Trealla loads rows with status = 'active' only.
-- status 'found' is a classification recorded after an LLM case succeeded.
-- One row is one editable unit. The engine predicates stay in the .pl files.

CREATE TABLE IF NOT EXISTS rules (
    id            SERIAL PRIMARY KEY,
    jurisdiction  TEXT NOT NULL,
    name          TEXT NOT NULL,
    prolog_code   TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'draft',
    version       INT  NOT NULL DEFAULT 1,
    updated_by    TEXT NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (jurisdiction, name)
);

CREATE INDEX IF NOT EXISTS idx_rules_active_jurisdiction
    ON rules (jurisdiction)
    WHERE status = 'active';
