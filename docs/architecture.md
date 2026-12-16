# Phase −1 · Architecture decisions

**Status** — proposed baseline for implementation review. The [original plan](original-plan.md) preserves the full product vision. This document resolves ambiguities for the first milestone. The decisions below can change before implementation.

## First proof

A single operator opens the local workspace, chooses the bundled print-room handoff and follows a draft from input to human approval. They can inspect the masked request, see budget usage, edit a draft and resume an interrupted review. A second tab holding an older revision cannot authorize an edit it has never seen.

The sample is intentionally unrelated to security. The detection pack will supply its own schemas, telemetry catalog, tests and targets after this path works. A core dependency check will reject imports from packs or samples. Run the sample with the detection pack absent.

## Architecture

```mermaid
flowchart LR
  UI["Local React workspace"] --> API["FastAPI session and review routes"]
  API --> WF["Workflow engine"]
  REG["Module registry"] -->|"Pinned definition"| WF
  WF -->|"Role and input reference"| AG["Agent engine"]
  AG --> GW["Gateway"]
  GW -->|"Masked request"| FAKE["Bundled scripted provider"]
  WF --> CHECK["Registered checks"]
  WF --> DB[("PostgreSQL")]
  GW --> DB
  AG -->|"Typed result"| WF
  API -->|"Read progress"| DB
```

| Component | Responsibility in 0A | Extension point |
| --- | --- | --- |
| Module registry | Resolve one bundled definition and its roles, schemas and checks by digest. Reject arbitrary paths. | Phase 1 validates imported blueprints before registration. |
| Workflow engine | Run an ordered graph, record transitions, stop at gates and wait for human decisions. | 0B adds bounded branching and delegation. Phase 7 edits the same format. |
| Agent engine | Construct a request from the current role and authorized artifacts, validate the response and bound repair. | Adapters own provider-specific history and capabilities. |
| Gateway | Check grants, mask the request, reserve spend and record a call before dispatch. | The only component eligible for external access in 0B. |
| Storage | Persist revisions, decisions and checkpoints in one database. | Full-text search and embeddings can wait until a retrieval use case exists. |
| Workspace | Show the current state and evidence for a decision. Submit explicit commands. | Module tabs, chat and nested workflows share the same server authorization. |

Use one application process with a database-backed worker and a private PostgreSQL service. Build the React client once and serve it from the API origin. Use PostgreSQL transactions for durable transitions and concurrency. Release every database lock before provider I/O. Limit 0A to the scripted provider, registered in-process checks and one worker. See the [security policy](security.md) for transport, session, isolation and retention requirements.

## What the engine accepts

[Workflow draft 0.1](../contracts/workflow.schema.json) covers a linear subset. Decode the UTF-8 YAML as a single document with JSON-compatible values. Reject duplicate keys, custom tags, aliases, merge keys and files over 64 KiB. Schema validation checks structure. The registry must then perform these semantic checks before any provider call.

1. Reserve the name `input`. Require distinct step IDs. The first source is `input`, and every following step consumes its immediate predecessor. Require one or more agents, one gate and one final approval, in that order.
2. Resolve every type and exact major version in the selected pack. Match outputs and inputs exactly. Preserve type and content across the gate and approval. Each registered agent and check must support the declared types.
3. Resolve roles, checks and the explicitly granted provider from a bundled allowlist. Reject missing or disabled dependencies. No workflow file grants itself permissions.
4. Pin the workflow, pack, schemas, fixture, adapter, prices and policy snapshot by digest. Apply current revocations on every new dispatch. Refuse a changed dependency during recovery.
5. Apply the smallest of the operator, workflow and role limits. All values in the sample are proposed demonstration caps. A missing price or unbounded request blocks dispatch.

The [sample](../examples/handoff/workflow.yaml) uses the [artifact definitions](../examples/handoff/types.schema.json) under the `handoff` namespace. For instance, `handoff.facts@1` resolves to the `facts` definition in version 1. A draft can pass its schema and still fail the `reviewable` gate. That gate rejects sensitive text, control characters and duplicate actions after whitespace and case normalization. An edit must pass the same gate. The schema stays provisional through the first two packs.

## Durable state

| Record | Identity and minimum stored information | Invariant |
| --- | --- | --- |
| Run | Run ID, pinned digests, status, cursor, version, token and spend limits, timestamps | One active worker per run. Update only the expected state and version. |
| Step | Run ID, step ID, attempt, input references, status, result reference | A committed result is reused on resume. A repair is a new attempt. |
| Artifact | Artifact ID, revision, type, digest, encrypted value, parent references, creation and expiry | Content is immutable. Editing creates a new revision and stales dependent decisions. |
| Invocation | Unique call ID, step attempt, provider, grant, reservation, status, receipt and settled usage | A specific dispatch has one receipt and at most one settlement. |
| Review | Review ID, run, step, artifact ID, revision, digest, state, authenticated operator and time | One decision for the exact pending review. Reject outdated submissions. |
| Command | Operator, route, idempotency key, body digest and result reference | Identical retries return the original result. Reusing the key with a different body fails. |
| Event | Run ID, increasing sequence, type, time, opaque references and usage counters | Append in the transaction that changed state. Exclude evidence and prompt text. |

An artifact digest is SHA-256 over the UTF-8 bytes of its RFC 8785 canonical JSON payload before encryption. Review identity also binds the artifact type, run, revision and step server-side. Expiry removes content under the retention policy. Append-only history applies within that lifetime. A provider transcript, when supported in 0B, is separate from the ordinary trace. Its retained request blocks must already be masked. If preserving an unmodified response would persist sensitive material, stop and require fresh input instead of silently rewriting history.

## One run, two calls

| Moment | State and expected record |
| --- | --- |
| Start | Validate fixture, definition and permissions. Create `queued` and acquire a worker lease to move to `running`. |
| Extract | Pass only the masked note to the reader. Save the validated facts and checkpoint before composing. |
| Compose | The writer receives the facts. Save brief revision 1. The check verifies the draft, then creates a pending review and moves to `awaiting_review`. |
| Edit | Keep the previous revision intact. Validate the new content, supersede the old review and issue a fresh review ID for revision 2. No extra model call is required. |
| Decide | Approval moves the run to `completed` with the exact accepted reference. Rejection moves it to `rejected` without an approved result. Both decisions are terminal. |

A gate failure stops the run as `failed`. Schema errors in agent output may use the bounded repair allowance. Refusal is terminal as `refused`. Unaffordable work ends as `budget_exhausted`. Cancel queued or paused work immediately. A running cancellation prevents further dispatch and discards late output while preserving billing. An uncertain charge remains in the ledger even if the run is cancelled or expires.

## Recovery and budget accounting

Reserve maximum charge and token use in the same transaction as the call intent. Use nonnegative integers in millionths of a US dollar. Round each estimated charge upward. Starts, retries and repairs all count. The budget check is `settled + reserved + new maximum <= cap`. Serialize competing reservations for each affected budget. A successful settlement replaces that call's reservation with actual usage. A provider reporting more than its bound triggers an accounting alert and blocks new calls.

| Last durable state | Safe action after interruption |
| --- | --- |
| `reserved` | Dispatch has not begun. Recheck permissions and reuse the reservation or release it on cancellation. |
| `dispatching` | The call might have reached its destination. Enter `needs_reconciliation`, keep the reservation and block retries. Check a receipt or a documented provider idempotency guarantee. |
| `received` | Validate the saved, permitted response locally. Settle usage once and commit the step result, event and cursor together. Never resend. |
| `settled` | Continue at the next incomplete step. Never repeat a completed decision or debit. |

Persist `dispatching` before handing the request to the adapter. A confirmed unexecuted request can be closed and retried under a new attempt. A confirmed result can be recorded and processed once. If no proof is available, the operator can close the run, charge the full reservation conservatively and initiate a distinct run. A worker restart alone never authorizes another charge.

## Local API surface

All commands require an authenticated session and an idempotency key. Mutations additionally require origin and anti-forgery checks. Resolve authorization before returning cached command results. Provide stable reason codes and keep raw payloads out of errors.

| Route | Behavior |
| --- | --- |
| `POST /api/runs` | Accept a bundled workflow and fixture ID. Return 202 and a run ID. Reject arbitrary text, paths or destinations. |
| `GET /api/runs/{id}` | Return progress, budget, sanitized preview and the current review with an opaque ETag. Exclude private provider history. |
| `GET /api/runs/{id}/events?after=N` | Return ordered metadata since sequence N. A reconnect can safely reread the same page. |
| `POST /api/runs/{id}/edits` | Require the current review ETag in `If-Match`. Validate proposed fields and reissue the review atomically. |
| `POST /api/runs/{id}/decisions` | Require `If-Match` and the [decision body](../contracts/decision.schema.json). Verify the actor, run, pending review, revision and digest. |
| `POST /api/runs/{id}/cancel` | Stop future work and preserve unsettled accounting. |
| `DELETE /api/runs/{id}` | Remove payloads and related indexes, retaining only required unresolved accounting. |

Return 401 for missing authentication, 403 for denied authority, 409 for a conflicting operation, 412 for a stale ETag, 422 for invalid content and 428 for a missing required precondition. Retry lookup precedes the current-state precondition for identical authorized commands. A changed draft always receives a different review ID and ETag.
