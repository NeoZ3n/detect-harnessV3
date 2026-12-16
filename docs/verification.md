# Phase 0A verification

> Historical Phase 0A material. The scope and results below apply to the earlier lab. See the [current platform guide](platform.md) for the expanded build and its limits.

**Linux result** — 109 Python tests, five React tests, a TypeScript production build and a Chromium walkthrough passed. The browser used the actual local API, worker and PostgreSQL. The provider returned scripted responses. No paid calls were made.

| Item | Tested configuration |
| --- | --- |
| Application | Revision `5f4e18b` with the contract tests and HTTP test dependency in `6101c11` |
| Host | Debian 13, Python 3.12.14, Node.js 24.22.3, Docker 29.9.2 |
| Data store | PostgreSQL 17.12 in Docker, loopback port 55432, non-superuser application role |
| Browser | Playwright 1.62.0 and Chromium 156, desktop 1440 × 920 and mobile viewport 390 × 844 |
| Fixture SHA-256 | `b3bb1cc3bb93abbacfe554a91b0f6b55125ba5a69e8f636e6d1cbfe3827eb0d4` |

## Recorded walkthrough

1. The [sign-in screen](screens/01-login.png) took a one-time code from the local process. The [new run form](screens/02-setup.png) displayed the simulated budget and the masked version of the sample.
2. Starting the run from the keyboard produced a [pending draft](screens/03-review.png). The reader and writer consumed 500 simulated tokens altogether. The settled amount was $0.001 against a $0.006 cap.
3. A preset edit created [revision 2](screens/04-mobile.png). Submitting revision 1 from a second tab produced a stale-review warning. The test terminated the server process, started it on the same port and authenticated again.
4. The new process returned revision 2 and two calls. The user approved that revision. The [activity record](screens/05-approved.png) showed the final decision.
5. The [interruption case](screens/06-interrupted.png) kept $0.001 reserved and showed one call. Resolving the charge closed the run without another dispatch. The browser also exercised the budget, refusal, invalid output, failed gate, successful repair, rejection and cancellation paths. It deleted its own test runs and signed out.

No external browser requests or page exceptions were observed. The screenshot sequence omits the launch code. All amounts in the screenshots are simulated.

## Evidence by acceptance case

| Case | Observed result | Reproduction |
| --- | --- | --- |
| T01 | Migrations succeeded on fresh schemas and on repeated startup. The sample ran without a detection pack. | `test_runtime.py`, `test_contracts.py`, browser restart |
| T02 | Authentication, origin, host, token, expiration and session rotation checks denied unauthorized requests. | `test_api.py` |
| T03 | Malformed definitions, unregistered roles, bad dependencies and unsupported types were rejected. | `test_registry.py` |
| T04 | Duplicate starts returned one run. Competing worker calls and competing approval commands produced a single outcome. | `test_runtime.py` |
| T05 | The expected masked note and the authorized facts reached the two roles. Encrypted artifacts excluded the plaintext marker. Corrupt ciphertext stopped the affected run. | `test_gateway.py`, `test_runtime.py` |
| T06 | A masking failure released the reservation before dispatch. Tested nonlocal socket operations and non-loopback database URLs were denied. | `test_api.py`, `test_local.py`, `test_runtime.py` |
| T07–T09 | The exact revision survived a process restart. A stale tab was denied. A repeated command did not duplicate the approval. Rejection ended the run. | `test_runtime.py`, `browser_flow.py` |
| T10–T11 | Repair attempts stopped at the limit. Simulated caps of 1,399 and 1,400 micro-USD blocked and allowed the second call respectively. A 699-token cap independently blocked it. | `test_runtime.py`, `test_gateway.py` |
| T12 | Injected interruptions at reservation, dispatch, receipt and settlement produced the four documented recovery states. | `test_runtime.py` |
| T13 | Replayed receipts after deletion settled once. Invalid usage required reconciliation. A separate command resolved orphaned holds without recreating content. | `test_runtime.py`, `core/ledger.py` |
| T14 | Synthetic clock advances removed expired drafts and metadata separately. Deletion preserved outstanding holds. | `test_runtime.py` |
| T15 | Keyboard start, responsive review, a restart and event cursor checks passed. The browser refreshed against the restarted server. | `browser_flow.py`, `test_runtime.py` |

## Reproduce

Follow [setup](setup.md). Run the Python suite from the project root with the development requirements and database ready. The tests use fresh temporary database schemas. Run the client tests and build with `npm --prefix web test` and `npm --prefix web run build`.

For the optional browser check, activate the virtual environment. Install `playwright==1.62.0` and an available Chromium build. Use `python -m playwright install chromium` if a local browser is unavailable. Set `CHROMIUM_PATH` to use a specific compatible executable. Run `python tests/browser_flow.py`. The test starts and stops its own application processes on a temporary loopback port. Its screenshots are optional. Request them with `--screenshots` followed by a private directory.

## Limits

Windows, DPAPI and Docker Desktop still require a Windows verification run. The browser check exercises the synthetic workflow and a restarted server. It does not certify arbitrary packet loss, every native network path, general-purpose redaction, or accessibility compliance. No untrusted code is supported. Provider behavior, real event processing and detection accuracy belong to later milestones.
