-- One upgrade per transaction. Synthetic payloads live only in encrypted artifacts.
CREATE TABLE runs (
 id text PRIMARY KEY,
 pinned text NOT NULL,
 scenario text NOT NULL,
 status text NOT NULL,
 cap integer NOT NULL CHECK(cap >= 0),
 token_cap integer NOT NULL,
 cursor integer NOT NULL DEFAULT 0,
 revision integer,
 reason text,
 created_at timestamptz NOT NULL,
 updated_at timestamptz NOT NULL
);
CREATE TABLE artifacts (
 run_id text REFERENCES runs ON DELETE CASCADE,
 step text NOT NULL,
 revision integer NOT NULL,
 type_id text NOT NULL,
 sha256 text NOT NULL,
 ciphertext bytea NOT NULL,
 created_at timestamptz NOT NULL,
 PRIMARY KEY (run_id, step, revision)
);
CREATE TABLE reviews (
 id text PRIMARY KEY,
 run_id text NOT NULL REFERENCES runs ON DELETE CASCADE,
 revision integer NOT NULL,
 sha256 text NOT NULL,
 state text NOT NULL CHECK(state IN ('pending','approved','rejected','superseded','cancelled')),
 created_at timestamptz NOT NULL,
 decided_at timestamptz,
 UNIQUE(run_id, revision)
);
CREATE UNIQUE INDEX one_pending_review ON reviews(run_id) WHERE state='pending';
CREATE TABLE calls (
 id text PRIMARY KEY,
 run_id text NOT NULL REFERENCES runs ON DELETE CASCADE,
 step text NOT NULL,
 attempt integer NOT NULL,
 phase text NOT NULL CHECK(phase IN ('reserved','dispatching','received','settled','released')),
 code text,
 tokens integer,
 cost integer,
 UNIQUE(run_id, step, attempt)
);
CREATE UNIQUE INDEX one_pending_call ON calls(run_id) WHERE phase IN ('reserved','dispatching','received');
-- One opaque accounting hold survives deletion if delivery is uncertain.
CREATE TABLE holds (
 call_id text PRIMARY KEY,
 amount integer NOT NULL,
 tokens integer NOT NULL,
 created_at timestamptz NOT NULL
);
CREATE TABLE events (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 run_id text NOT NULL REFERENCES runs ON DELETE CASCADE,
 kind text NOT NULL,
 step text,
 at timestamptz NOT NULL,
 cost integer
);
CREATE INDEX run_events ON events(run_id,seq);
CREATE TABLE commands (
 key_hash text PRIMARY KEY,
 fingerprint text NOT NULL,
 run_id text NOT NULL,
 created_at timestamptz NOT NULL
);
CREATE INDEX run_commands ON commands(run_id);
