# Phase −1 · Architecture decisions

> Historical Phase 0A material. The scope and results below apply to the earlier lab. See the [current platform guide](platform.md) for the expanded build and its limits.

**Status** — Phase 0A implements the offline subset described here. See the [setup guide](setup.md) for a local walkthrough and the [original plan](original-plan.md) for the wider roadmap. Provider integration, imported modules and the detection pack remain future work.

## First proof

A single operator opens the local workspace, chooses the bundled print-room handoff and follows a draft from input to human approval. They can inspect the masked request, see budget usage, apply a preset edit and resume an interrupted review. A second tab holding an older revision cannot authorize an edit it has never seen.

The sample is intentionally unrelated to security. The detection pack will supply its own schemas, telemetry catalog, tests and targets after this path works. The composition root in [bundles.py](../bundles.py) registers the sample explicitly. The workflow runs with the detection pack absent.

## Architecture

```mermaid
flowchart LR
  UI["Local React workspace"] --> API["FastAPI session and review routes"]
  API --> WF["Workflow engine"]
  REG["Module registry"] -->|"Pinned definition"| WF
  WF -->|"Step and input"| AG["Scripted agent step"]
  AG --> GW["Gateway"]
  GW -->|"Masked request"| FAKE["Bundled scripted provider"]
  WF --> CHECK["Registered checks"]
  WF --> DB[("PostgreSQL")]
  AG -->|"Typed result"| WF
  API -->|"Read progress"| DB
```

| Component | Responsibility in 0A | Extension point |
| --- | --- | --- |
| Module registry | Resolve one bundled definition and its roles, schemas and checks by digest. Reject arbitrary paths. | Phase 1 validates imported blueprints before registration. |
| Workflow engine | Run an ordered graph, record transitions, stop at gates and wait for human decisions. | 0B adds bounded branching and delegation. Phase 7 edits the same format. |
| Agent step | Use the current role and authorized artifacts, reconstruct the scripted result, validate it and bound repair. | Adapters own provider-specific history and capabilities. |
| Gateway | Mask input and check the role, price, schema and approved request digest. The runtime records reservations and calls. | The only component eligible for external access in 0B. |
| Storage | Persist revisions, decisions and checkpoints in one database. | Full-text search and embeddings can wait until a retrieval use case exists. |
| Workspace | Show the current state and evidence for a decision. Submit explicit commands. | Module tabs, chat and nested workflows share the same server authorization. |

Use one application process with a database-backed worker and a private PostgreSQL service. Build the React client once and serve it from the API origin. Use PostgreSQL transactions for durable transitions and concurrency. A PostgreSQL session advisory lock serializes worker steps per schema. Transactions finish before scripted dispatch. Limit 0A to the scripted provider, registered in-process checks and one worker. See the [security policy](security.md) for transport, session, isolation and retention requirements.

## What the engine accepts

[Workflow draft 0.1](../contracts/workflow.schema.json) covers a linear subset. Decode the UTF-8 YAML as a single document with JSON-compatible values. Reject duplicate keys, custom tags, aliases, merge keys and files over 64 KiB. Schema validation checks structure. The registry must then perform these semantic checks before any provider call.

1. Reserve the name `input`. Require distinct step IDs. The first source is `input`, and every following step consumes its immediate predecessor. Require one or more agents, one gate and one final approval, in that order.
2. Resolve every type and exact major version in the selected pack. Match outputs and inputs exactly. Preserve type and content across the gate and approval. Each registered agent and check must support the declared types.
3. Resolve roles and checks from the one trusted bundle. Reject unregistered references. The endpoint and provider are fixed by the application.
4. Verify the bundled data digest at startup. Bind each run to the workflow, schemas, fixture, registry, gateway and sample code by digest. Block resumed work and review decisions on a mismatch. Phase 0B adds revocation of live grants.
5. Apply the selected run cost cap within the bundled maximum. Also enforce workflow token and call limits, bounded role costs and per-step repair limits. A missing price blocks dispatch.

The [sample](../examples/handoff/workflow.yaml) uses the [artifact definitions](../examples/handoff/types.schema.json) under the `handoff` namespace. For instance, `handoff.facts@1` resolves to the `facts` definition in version 1. A draft can pass its schema and still fail the `reviewable` gate. That gate rejects sensitive text, control characters and duplicate actions after whitespace and case normalization. An edit must pass the same gate. The schema stays provisional through the first two packs.

## Durable state

| Record | Identity and minimum stored information | Invariant |
| --- | --- | --- |
| Run | Run ID, bundle digest, scenario, status, cursor, current revision, token and cost caps, timestamps | Serialize changes under the run row lock. Reuse committed steps on resume. |
| Artifact | Run ID, step, revision, type, digest, encrypted value and creation time | Content is immutable. Editing creates a new revision and supersedes the pending review. |
| Invocation | Call ID, run, step, attempt, phase, receipt code and usage | At most one outstanding call per run. A repair creates a new attempt. |
| Hold | Call ID, amount, token reservation and creation time | Unresolved holds can survive run deletion. Settlement removes a hold once. |
| Review | Review ID, run, revision, digest, state and timestamps | One pending review per run. Reject outdated submissions. |
| Command | Hashed idempotency key, request fingerprint, run ID and timestamp | During retention, identical retries return the original ID. Conflicting reuse fails. |
| Event | Increasing sequence, run ID, kind, time, step and optional cost | Append in the transaction that changed state. Exclude evidence and prompt text. |

An artifact digest is SHA-256 over compact UTF-8 JSON with sorted keys before encryption. The bundled values use simple strings, small integers and ASCII field names. AES-GCM authenticates the run ID, step ID, revision, type and digest with the encrypted content. Expiry removes content under the retention policy. A provider transcript, when supported in 0B, is separate from the ordinary trace. Its retained request blocks must already be masked. If preserving an unmodified response would persist sensitive material, stop and require fresh input instead of silently rewriting history.

## One run, two calls

| Moment | State and expected record |
| --- | --- |
| Start | Validate fixture, definition and permissions. Create `queued` and acquire a worker lease to move to `running`. |
| Extract | Pass only the masked note to the reader. Save the validated facts and checkpoint before composing. |
| Compose | The writer receives the facts. Save brief revision 1. The check verifies the draft, then creates a pending review and moves to `awaiting_review`. |
| Edit | Keep the previous revision intact. Select a bundled variant, validate it, supersede the old review and issue a fresh review ID for revision 2. Reverting to the original also creates a new revision. No extra model call is required. |
| Decide | Approval moves the run to `completed` with the exact accepted reference. Rejection moves it to `rejected` without an approved result. Both decisions are terminal. |

A gate failure stops the run as `failed`. Schema errors in agent output may use the bounded repair allowance. Refusal is terminal as `refused`. Unaffordable work ends as `budget_exhausted`. Cancel queued or paused work immediately. A running cancellation prevents further dispatch and discards late output while preserving billing. An uncertain charge remains in the ledger even if the run is cancelled or expires.

## Recovery and budget accounting

Reserve maximum charge and token use in the same transaction as the call intent. Use nonnegative integers in millionths of a US dollar. Each attempt, including repairs and refusals, uses a simulated charge. The maximum per call is 1,000 micro-USD and 500 tokens. The budget check is `settled + reserved + new maximum <= cap`. Serialize competing reservations for each affected budget. A successful settlement replaces that call's reservation with actual usage. Role prices outside the bound fail validation before dispatch. An unexpected receipt code, negative usage or usage above the reservation pauses the run for reconciliation.

| Last durable state | Safe action after interruption |
| --- | --- |
| `reserved` | Dispatch has not begun. Recheck permissions and reuse the reservation or release it on cancellation. |
| `dispatching` | The call might have reached its destination. Enter `needs_reconciliation`, keep the reservation and block retries. Only explicit settlement can close the uncertain call in 0A. |
| `received` | Reconstruct the scripted output from the receipt code and the pinned bundle. Settle usage once and commit the validation outcome, event and cursor together. Never resend. |
| `settled` | Continue at the next incomplete step. Never repeat a completed decision or debit. |

Persist `dispatching` before handing the request to the adapter. In the interruption scenario, the scripted provider deliberately drops its receipt. The operator can settle the full hold while the run is in `needs_reconciliation`. Settlement marks the run `failed` and never dispatches another request. Reconcile before cancellation, expiry or deletion. Use the [local ledger command](setup.md#unresolved-simulated-charges) for a hold left after those actions. Provider-side receipt lookup remains future work.

## Local API surface

Every API request except sign-in requires a session. All mutations require the exact local Origin. Authenticated mutations also require `X-CSRF-Token` and a UUIDv4 `Idempotency-Key`. POST bodies must be fixed-length JSON of at most 8 KiB. Run commands check authorization before returning a cached result.

| Route | Behavior |
| --- | --- |
| `POST /api/session` | Exchange the terminal code in `token` for an HttpOnly cookie and the session’s CSRF token. |
| `GET /api/session` | Return the current CSRF token. |
| `DELETE /api/session` | Invalidate the session and issue a fresh terminal code. |
| `GET /api/runs` | List local runs and provide the synthetic source, masked note, draft presets and maximum budget. |
| `POST /api/runs` | Accept a bundled workflow and fixture ID, optional scenario and optional cost cap. Return 202 and a run ID. Reject arbitrary text, paths or destinations. |
| `GET /api/runs/{id}` | Return progress, budget, sanitized preview and the current review with an opaque ETag. Exclude private provider history. |
| `GET /api/runs/{id}/events?after=N` | Return ordered metadata since sequence N. A reconnect can safely reread the same page. |
| `POST /api/runs/{id}/edits` | Require the current review ETag in `If-Match`. Choose `edit` or `compose` in the `choice` field. Revalidate the preset and reissue the review atomically. |
| `POST /api/runs/{id}/decisions` | Require `If-Match` and the [decision body](../contracts/decision.schema.json). Verify the actor, run, pending review, revision and digest. |
| `POST /api/runs/{id}/cancel` | Stop future work and preserve unsettled accounting. |
| `POST /api/runs/{id}/reconcile` | Submit `{"action":"settle"}` to close a run awaiting reconciliation at the full reserved usage. |
| `DELETE /api/runs/{id}` | Remove run records and payloads. An outstanding hold and the deletion idempotency record can remain. A late receipt releases that hold once and records only the settlement metadata. |

Return 401 for missing authentication, 403 for denied authority, 409 for a conflicting operation, 412 for a stale ETag, 422 for invalid content and 428 for a missing required precondition. Retry lookup precedes the current-state precondition for identical authorized commands. A changed draft always receives a different review ID and ETag.
