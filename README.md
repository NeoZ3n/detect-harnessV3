# deforge

A local, single-operator workspace for detection engineering. You can turn a text skill into a tab, run a supervised agent, assemble workflows, and trace a proposed detection back to the evidence and telemetry supporting it.

**Build status** — This is the first platform build across Phases 0–8. The Python sources and React client were compiled. Application tests, browser walkthroughs, provider calls, emulator runs and SIEM validation are deferred. Start with synthetic or de-identified material. The app exports files and has no SIEM deployment path.

## Start on Windows

Use Python 3.12 and Docker Desktop with Linux containers. Extract the ZIP into a private directory. For the offline default, double-click **Start-deforge.cmd**. It installs Python dependencies on first use, starts the database and displays the local address and sign-in code.

For manual setup, open PowerShell in the `deforge` folder, then run the following commands. The ZIP includes the compiled client. For a Git checkout, build the client first using the source instructions below.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m core.local
.\.venv\Scripts\python.exe -m core
```

Open **http://127.0.0.1:3000/** on the same machine. Enter the single-use code printed in the terminal. For subsequent launches, run the last two commands. Sign-out, restart or 30 minutes of inactivity requires a new code. Press Ctrl+C to stop the server. Use `docker compose stop db` to stop PostgreSQL while keeping the data volume.

## Start on Linux

Use Python 3.12, venv, pip, Docker Engine and Compose v2. Run these commands from the extracted `deforge` directory.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m core.local
.venv/bin/python -m core
```

## Build the client from source

Use Node.js 22.12 or later. In PowerShell use `npm.cmd` if scripts are restricted. The server serves the resulting `web/dist` from the same origin as the API.

```sh
npm --prefix web ci
npm --prefix web run build
```

Installation downloads packages and the PostgreSQL image. By default the running app binds to loopback and disables model, MCP, public feed and emulator requests. You can work with local files and worksheets without a model key. See [connection controls](docs/platform.md#connection-controls) for optional integrations.

## Find your starting point

| Goal | Where to begin |
| --- | --- |
| Work from evidence | **Log knowledge** to record collection, then **Hypothesis to rule** and **Rule review** |
| Check an existing detection | **Rule review** accepts a supported Sigma rule or KQL filter and optional labelled events |
| Read a report | **Threat reports** for source-linked observations, then **Scenario designer** for coverage |
| Use your own method | **Import skill** accepts a local folder, ZIP or text. The [editorial example](packs/sample/README.md) works outside detection engineering |
| Build a reusable process | **Workflow builder** for typed steps, branches, gates, review and publication |
| Work with a model | **Integrations** for provider grants, then **Chat** or **Agent** |
| Find a previous result | **Artifacts** for versions and handoffs, **Runs** for activity and budgets |

Use **Ctrl+K** to find a page or artifact. The original scripted handoff remains available in **Run lab**.

## Keep the project recoverable

PostgreSQL 17 listens on `127.0.0.1:55432`. First launch applies the database migrations, including project schema version 3. Back up an existing installation before upgrading. Keep the Docker volume and the matching private `.state` directory together. Copying the source alone does not transfer an existing project. Windows protects the data key with DPAPI under your account. Linux uses an owner-only file. Losing this key prevents recovery.

[Platform guide and limits](docs/platform.md) · [Original development plan](docs/original-plan.md) · [Historical Phase 0A verification](docs/verification.md)
