# deforge

**Phase 0A · Local workflow demonstrator**

Run a synthetic shift handoff through two scripted agents, inspect local masking, test what happens at a budget limit and approve an exact draft revision. An interrupted review survives an application restart. An uncertain call pauses for a decision before any retry.

[Setup and first run](docs/setup.md) · [Tested walkthrough](docs/verification.md) · [Architecture](docs/architecture.md) · [Security policy](docs/security.md)

![The local workspace showing the masked note and draft awaiting a decision](docs/screens/03-review.png)

## Try the demonstration

The release ZIP includes the compiled web client. With Docker running locally, use Python 3.12 to create a virtual environment, install `requirements.txt`, run `python -m core.local` once for the database and start `python -m core` in that environment. The [setup guide](docs/setup.md) includes exact PowerShell and Linux commands for the ZIP and a source checkout.

Select **Standard run**, then **Start run**. Compare **Original** with **Masked** and choose **Edit draft**. Save the preset revision. Stop and restart the server, sign in again and approve revision 2. **Run activity** should still show two simulated calls. For the failure path, try **Interrupted call** and inspect the held amount before resolving it.

| Scenario | Expected outcome |
| --- | --- |
| Standard run | Two steps complete and the draft waits for a human decision. |
| Budget limit | The second reservation is refused before dispatch. |
| Interrupted call | A missing receipt holds the simulated charge for reconciliation. |
| Provider refusal | The workflow stops after the first call. |
| Successful repair | One retry produces valid output. The draft reaches review after three calls. |
| Invalid output | Two repairs exhaust the allowance and the workflow stops. |
| Failed validation | A duplicate action fails the final gate. No draft reaches review. |

## Scope

All identities and secrets in the example are fictional. Only the registered sample and preset revisions are accepted. The masker is specific to that sample. Keep real evidence, credentials and untrusted skills out of this build. The application uses no live model, external tools or SIEM access. Displayed costs are simulated. Dependency installation can require internet access.

The handoff demonstrates the platform independently of the future detection pack. The [detection pack design](docs/detection-pack.md) describes the planned rule authoring and review workflows. The [Phase 0 plan](docs/phase-0.md) separates this milestone from provider integration. The [original proposal](docs/original-plan.md) is preserved verbatim.

## Project map

| Path | Purpose |
| --- | --- |
| `core/` | Local API, bundled registry, masking gateway, runtime, storage and database setup |
| `bundles.py` | Explicit registration of the trusted sample |
| `contracts/` | Draft JSON Schemas for workflows and review decisions |
| `examples/handoff/` | Workflow, synthetic note, schemas, roles, checks and decision examples |
| `web/` | React and TypeScript interface with bundled local fonts |
| `tests/` | Unit, database, HTTP and browser checks |
| `docs/` | Architecture, security, acceptance criteria, setup and recorded results |
