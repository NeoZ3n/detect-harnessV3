-- Local project records have an independent lifetime from short-lived demo runs.
CREATE TABLE workspace_versions (
    id text NOT NULL,
    rev integer NOT NULL CHECK (rev > 0),
    kind text NOT NULL,
    updated timestamptz NOT NULL,
    encrypted bytea NOT NULL,
    PRIMARY KEY(id,rev)
);
CREATE INDEX workspace_history ON workspace_versions(kind, id, rev DESC);
CREATE TABLE workspace_requests (
    request_hash char(64) PRIMARY KEY,
    recorded timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX workspace_requests_time ON workspace_requests(recorded);
