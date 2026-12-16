# Phase 0 delivery plan

> Historical Phase 0A material. The scope and results below apply to the earlier lab. See the [current platform guide](platform.md) for the expanded build and its limits.

**Phase 0A approved and implemented offline.** The first milestone proves the workflow on a local machine with synthetic inputs. It needs no provider account, API key, SIEM connection or real event data. The second milestone covers live adapters and the remaining Phase 0 requirements from the [original plan](original-plan.md).

## What the user sees

Choose the bundled print-room handoff, start a run and inspect the masked request. The sample converts a fictional handoff into a short summary and a list of actions. The page shows two model steps, a validation result and a review card. Select the preset edit, revert to the initial draft, approve or reject. After a restart the same draft and decision history must appear. Approval completes the run and leaves the approved version in the workspace. This example exercises the same controls a detection pack will use.

## 0A · Offline workflow

The table records the delivery targets. See the [setup guide](setup.md) to reproduce the flow and the [verification report](verification.md) for observed results and untested items.

| ID | Work and deliverable | Evidence required to finish |
| --- | --- | --- |
| A1 | Set up Python, FastAPI, Pydantic, React with TypeScript and a loopback-only PostgreSQL service. Serve the built UI and API from one origin. Add schema migrations and a single local startup guide. | Fresh database starts, a restart preserves the schema and an untrusted origin cannot start a run. Only bundled fixtures are accepted. |
| A2 | Define the typed records, enforce the [draft workflow format](../contracts/workflow.schema.json) and check references, versions, input types, registered roles, graph order and limits before starting work. | The sample loads. Unknown fields, unknown operations, duplicate step IDs, future references, incompatible inputs and unregistered roles fail before a call is recorded. |
| A3 | Add immutable artifact versions, linear step checkpoints, run events and one active worker per database schema. Pin the bundled workflow and scripted provider by digest. | Replaying the same start request returns the same run. Conflicting reuse returns a conflict. An edit creates a revision and preserves earlier encrypted content until expiry. Run detail returns the current revision. |
| A4 | Route calls through the gateway. Use a deterministic in-process provider, a local masker, a fixture-only price schedule, durable call IDs and an atomic budget reservation. | Captured requests and ordinary traces contain none of the planted identities or secrets. An unexpected request digest, an unregistered role or an unaffordable request results in zero dispatches for that attempt. |
| A5 | Connect the two model steps, schema checks, bounded repair and the approval pause. Implement recovery for a crash before dispatch, during a call and after a checkpoint. | Completed steps stay complete. A call with an unknown outcome holds its reservation and pauses for explicit settlement. A recorded receipt permits local reconstruction. A refusal produces no partial success. Repair stops after two extra attempts per agent, subject to the run budget. |
| A6 | Add run detail, request preview, progress, costs, preset edit, approval, rejection and cancellation. Enforce compare-and-set on the reviewed revision in the API. | Two tabs reviewing different revisions cannot approve stale content. A double click creates one decision. Rejecting a valid draft leaves no approved result. |
| A7 | Run the [acceptance cases](acceptance.md) against a fresh database and after restart. Document supported Windows and Docker setup, cleanup, limitations and reproduction steps. | Provide a test report, a recorded local walkthrough and an explicit list of platform checks still outstanding. Windows compatibility requires a Windows run. |

**Exit review.** Demonstrate a successful run and a failed run in the same build. Show the masked call, the consumed budget, the exact approved revision and evidence that interrupting the worker did not duplicate a completed call. An offline pass says nothing about a paid model's quality.

## 0B · Provider integration and remaining work

| ID | Work | Acceptance |
| --- | --- | --- |
| B1 | Add separate Anthropic and OpenAI-compatible adapters, capability profiles, price records and protected credential lookup. | Recorded fixtures cover tool requests, structured responses, partial streams, usage, timeouts, refusal and unsupported options. Each provider keeps its own transcript. |
| B2 | Add explicit destination grants, masked cloud requests, model-specific limits, controlled tool calls and handoff via artifacts. | One denied permission prevents every corresponding attempt, including repair and fallback. Only one approved provider receives each request. |
| B3 | Extend the workflow with bounded branches, loops, parallel steps, delegation and a live diagram. | Validate graph bounds and agent allowlists before launch. Concurrent agents requesting the last available budget cannot overspend. Edits stale all affected descendants. |
| B4 | Add encrypted replay records, reference retrieval and separate approval for durable memory. | A run can resume on its pinned model from permitted records. A deleted or expired payload requires new input. Unapproved memory stays out of subsequent runs. |
| B5 | With explicit provider and spend approval, repeat a synthetic multi-step case on each configured service. | Both services produce a schema-valid result. Verify traffic redaction, actual cost reporting, budget refusal, recovery and provider refusal handling. Record unavailable checks separately. |

## Decisions at review

- **0A approved** — the synthetic handoff example, PostgreSQL and an offline runtime independent of the detection pack.
- **Before live calls** — select exact endpoints, models, spending caps, approved data categories and retention. No paid destination is enabled by this plan.
- **Before Phase 1** — review Phase 0 results and scope the importer separately. Plugins, MCP servers, third-party code, custom panels and deployment are outside 0A and 0B. Only the built-in tools used by the tests can run.
