-- Preserve only the usage receipt for an already deleted request.
CREATE TABLE late_settlements (
    call_id text PRIMARY KEY,
    cost integer NOT NULL,
    tokens integer NOT NULL,
    settled_at timestamptz NOT NULL
);
