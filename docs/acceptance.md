# Acceptance cases

These are proposed checks for the implementation. The examples below are synthetic. Passing a document or schema check cannot establish that the runtime, browser or security controls work.

## Test inputs

Use the bundled [print-room fixture](../examples/handoff/fixture.json), [workflow](../examples/handoff/workflow.yaml) and [decisions](../examples/handoff/decisions.json). The file includes expected results for a test oracle. Runtime agents can see only their authorized input. The sample names, host and token are planted markers. Never use production credentials.

Use a test clock and an in-process provider with a dispatch counter. Reserve up to 500 tokens and 1,000 micro-USD per call. In the normal case, the reader uses 200 tokens and 400 micro-USD. The writer uses 300 tokens and 600 micro-USD. These are simulated amounts. Actual spend is zero. A test override can only lower limits. Inject faults through the test runner, with no HTTP route for fault injection.

## 0A · Offline exit criteria

| ID | Exercise | Expected observation |
| --- | --- | --- |
| T01 | Start with a fresh database and the sample pack alone. Run the same migrations twice. Restart the application. | One valid schema, one sample definition and no dependency on a detection pack. Only loopback services are published. |
| T02 | Request a run without authentication. Try an approval with the wrong origin, forged token, mismatched host or expired session. | Deny each request before state changes. After restart, require a fresh session to read the surviving draft. |
| T03 | Insert an unknown property, a tool URL, a fourth repair, a duplicate key or a YAML alias. Separately try a duplicate step ID, unknown role, incompatible type, missing approval or future dependency. | Record the specific parsing, schema or semantic error. No run, reservation or provider request is created. |
| T04 | Submit an identical start twice, then reuse the key with another body. Start two workers for the same run. | Same run for the duplicate, conflict for the changed request and exactly one committed result per step. |
| T05 | Capture the reader and writer inputs and inspect traces, database payloads and error diagnostics. Compare the first input with the fixture's masked note. | The same person has the same placeholder in prose and in the path. No original marker leaves the masker. The writer sees just the facts. Stored payloads are encrypted. Metadata contains no prompt text. |
| T06 | Simulate a masker error, unauthorized destination, unclassifiable secret, absent price or revoked permission at dispatch. Attempt outbound access from the restricted runtime. | No provider dispatch for the affected call, no external traffic and no leaked secret in the failure notice. Release any unused reservation. |
| T07 | Run both agents and observe the review pause. Restart, sign in again, approve once and repeat that exact command. | One pending review survives restart. Two total dispatches, 500 tokens used, 1,000 micro-USD settled, zero reserved, one completed result and one approval record. |
| T08 | Open the same review twice. Edit in one tab using the fixture's edit. Submit the initial decision and old ETag from the other tab. Then submit the current decision. | The initial decision is schema-valid but stale. Return 412 and leave revision 2 pending. Only the second decision completes revision 2. No extra model call. |
| T09 | Use a current ETag with another review ID or altered digest. Try a missing ETag and an edit with two actions differing only by case. Reject a valid draft. | Return 409, 428 and 422 respectively. Rejection ends the run with no approved artifact. No decision can revive it. |
| T10 | Return invalid reader output three times. Separately return a provider refusal and a validly shaped draft that fails the gate. | At most three reader attempts including the initial call. Refusal ends immediately. A gate failure prevents review. No automatic provider change or partial success. |
| T11 | Set the run cap to 1,399 micro-USD. Repeat at 1,400. Lower the token cap independently to 699. | After the reader settles 400, the next reservation needs 1,000. The first run blocks it, the second allows it. The token-limited run stops before a second call. |
| T12 | Interrupt after reservation, after marking dispatch, after receiving a durable response and after settlement. Restart for each case. | Reuse the pending reservation once, pause for reconciliation, process the saved response locally or advance to the next step, respectively. Never create a second debit for the same call. |
| T13 | Cancel while a call is in flight. Delete the run with the charge unresolved. Deliver its receipt twice. | No subsequent dispatch or new artifact. Keep the charge reserved through deletion. Account once for the receipt and preserve no deleted payload. |
| T14 | Advance a paused run by seven inactive days. Check a completed run at days 6 and 8, then check traces after day 30. | At the next purge, expired payloads disappear and cannot be resumed. No premature deletion. Metadata expires independently. Active reservations remain accounted for. |
| T15 | Complete the flow in a browser with keyboard navigation. Disconnect the event stream, reconnect from the last sequence and refresh at review. | Ordered updates with no duplicate visible events. Progress, budget, redacted preview, draft diff, decision and terminal status remain accessible. |

## Release evidence

Keep a row per case with the build ID, platform, fixture digest, expected and observed results, pass, fail or untested status, plus a sanitized evidence reference. T01–T15 apply to 0A. Check the target Windows and Docker configuration separately from a Linux development run. Unsupported hosts, missing keys and unavailable provider accounts must remain visible as untested.

0B extends these cases to concurrent reservations, two live provider families, per-model output constraints, refusal handling, permission revocation during pause, changed endpoints and encrypted replay. Phase 1 adds import and isolation checks from the [security policy](security.md). Phase 2 has separate [detection quality criteria](detection-pack.md#phase-2-acceptance).
