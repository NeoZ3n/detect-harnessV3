# Run the offline workspace

> Historical Phase 0A material. The scope and results below apply to the earlier lab. See the [current platform guide](platform.md) for the expanded build and its limits.

Use a private checkout on your own machine. Phase 0A accepts only the bundled synthetic note. Its scripted provider and displayed costs are simulated. No API keys or SIEM accounts are needed.

## Prerequisites

- Python 3.12 with pip and venv
- Node.js 22.12 or later with npm for a source build. The prebuilt ZIP can run without Node.js.
- A running local Docker Engine with Compose v2 and Linux containers. On Windows, use Docker Desktop in Linux container mode.
- Free local TCP ports 3000 for the app and 55432 for PostgreSQL

Initial setup downloads Python packages, npm dependencies and the PostgreSQL 17 Alpine image. Keep Docker on a local Unix socket or Windows named pipe. The app runs directly on the host and uses Docker only for PostgreSQL. The bundled web assets include the fonts.

## Release ZIP

Extract the ZIP into a private folder and open the extracted `deforge` directory in a terminal. Verify that `web/dist/index.html` is present. The client is already compiled. In Windows PowerShell with Docker Desktop running, use the following commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m core.local
.\.venv\Scripts\python.exe -m core
```

On Linux, use the Linux commands below and omit both npm steps for the ZIP. The regular runtime needs only `requirements.txt`. The development requirements add test dependencies. Open **http://127.0.0.1:3000/** locally and enter the single-use code printed by the last command.

## First launch from source

Run from the root of the checkout. The setup command creates local state, starts PostgreSQL, provisions the application role and tests its connection. The app applies database migrations at startup.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m core.local
.\.venv\Scripts\python.exe -m core
```

### Linux

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
npm --prefix web ci
npm --prefix web run build
.venv/bin/python -m core.local
.venv/bin/python -m core
```

Open **http://127.0.0.1:3000/** on the same computer. Enter the single-use sign-in code from the running terminal. Keep that terminal open and private. Sign-out, restart or 30 minutes without authenticated requests requires a fresh sign-in code.

## First checks

1. Start a regular print-room handoff. Compare the original note with its masked preview. The workflow should pause after two scripted calls.
2. Select the bundled edit. Check that the review points to revision 2.
3. Stop the application with Ctrl+C. Start it again with the same final command, sign in and open the paused run. Verify that revision 2 is still awaiting review and the call count remains two. Approve the draft.
4. Run the interruption scenario. Check the held budget before settling the uncertain call. Settlement closes the failed run without sending a duplicate request.

## Stop and resume

Stop the app with Ctrl+C before stopping the database. Run `docker compose stop db` in the checkout to keep the data volume. To restart, repeat the last two commands for your platform. The local setup command is safe to repeat. Rebuild the client when its source changes.

The ignored `.state` folder holds database credentials and the artifact key. Keep it private. Windows protects the key with DPAPI under the current account. Linux uses an owner-only key file. The Docker volume stores database records. Restore state and database together under the original account. Losing the key makes encrypted artifacts unreadable. Keep exports, backups and terminal screenshots free of credentials.

## Verification and troubleshooting

With PostgreSQL running, use `.venv/bin/python -m pytest -q` on Linux or `.\.venv\Scripts\python.exe -m pytest -q` on Windows. Integration tests create and remove isolated test schemas. Run `npm --prefix web test` on Linux or `npm.cmd --prefix web test` in PowerShell for client checks.

- **Database unavailable** — run `docker compose ps`. Check Docker Desktop, the local context and port 55432. Re-run the local setup command after resolving the problem.
- **Client unavailable** — rebuild the web client and reload the local address. The server expects compiled files in `web/dist`.
- **Lost sign-in code** — restart the app and use the new code from the terminal. Existing runs persist.
- **Incomplete local state** — restore the matching private folder from backup. Creating fresh credentials cannot unlock an existing database or its artifacts.

For isolated development, `DEFORGE_STATE_DIR` may designate a private absolute folder. Use the same setting for setup, server, Compose and tests. The Compose project still uses one persistent volume. An existing dedicated PostgreSQL installation can instead supply `DEFORGE_DATABASE_URL` as a PostgreSQL URI with a literal `127.0.0.1` host and no query parameters. In that case skip `core.local`, provision a dedicated database with schema creation rights and keep its URI out of version control and command history.

## Unresolved simulated charges

Use **Resolve charge** while the interrupted run is visible. If cancellation, expiration or deletion left an outstanding reservation, use the virtual environment's Python to run `python -m core.ledger`. It lists only unattended reservations. Inspect the ID and amount before running `python -m core.ledger --settle CALL_ID` with the listed ID. Settlement records the full simulated reservation once. It never restores a deleted run or sends another request.
