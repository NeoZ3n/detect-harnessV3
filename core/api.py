"""Single-operator HTTP boundary for the local workspace."""

import asyncio
import logging
import re
import secrets
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .runtime import Problem, Runtime

WEB_ROOT = Path(__file__).resolve().parents[1] / "web" / "dist"
COOKIE = "deforge_session"
IDLE_SECONDS = 30 * 60
UUID_PATTERN = r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$"
Identifier = Annotated[str, Field(pattern=UUID_PATTERN)]
BundleName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")]
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self'; "
        "font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'self'"
    ),
}
LOGGER = logging.getLogger("uvicorn.error")


class Payload(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class WorkspaceCommand(Payload):
    operation: str = Field(pattern=r"^[a-z][a-z0-9_]{1,30}\.[a-z][a-z0-9_.-]{0,70}$")
    data: dict = Field(default_factory=dict)


class Login(Payload):
    token: str = Field(min_length=1, max_length=128)


class Start(Payload):
    workflow: BundleName
    fixture: BundleName
    scenario: Literal["normal", "budget", "interrupt", "refusal", "repair", "invalid", "gate"] = (
        "normal"
    )
    max_cost_microusd: int = Field(6000, ge=0, le=6000)


class Edit(Payload):
    choice: BundleName


class Decision(Payload):
    review_id: Identifier
    revision: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["approve", "reject"]


class Reconcile(Payload):
    action: Literal["settle"]


def matches(value: str, expected: str) -> bool:
    return bool(expected and value.isascii() and secrets.compare_digest(value, expected))


class LocalSession:
    """Accessed only on the event loop. A new launch code invalidates all prior cookies."""

    def __init__(self, clock: Callable[[], float], announce: Callable[[str], None]):
        self.clock = clock
        self.announce = announce

    def rotate(self, token: str | None = None) -> None:
        self.session_id = self.csrf = ""
        self.launch_code = token or secrets.token_urlsafe(32)
        if token is None:
            self.announce(self.launch_code)

    def expire(self) -> None:
        if self.session_id and self.clock() - self.last_seen >= IDLE_SECONDS:
            self.rotate()

    def exchange(self, token: str) -> None:
        self.expire()
        if not matches(token, self.launch_code):
            raise Problem(401, "Invalid or already used sign-in code.")
        self.launch_code = ""
        self.session_id = secrets.token_urlsafe(32)
        self.csrf = secrets.token_urlsafe(32)
        self.last_seen = self.clock()

    def authorize(self, request: Request, mutation: bool) -> None:
        self.expire()
        if not matches(request.cookies.get(COOKIE, ""), self.session_id):
            raise Problem(401, "Sign in using the code in your terminal.")
        if mutation:
            tokens = request.headers.getlist("x-csrf-token")
            if len(tokens) != 1 or not matches(tokens[0], self.csrf):
                raise Problem(403, "Invalid session verification.")
            keys = request.headers.getlist("idempotency-key")
            if not keys:
                raise Problem(428, "An idempotency key is required.")
            if (
                len(keys) != 1
                or not re.fullmatch(UUID_PATTERN, keys[0])
                or UUID(keys[0]).version != 4
            ):
                raise Problem(422, "Use a version 4 UUID as the idempotency key.")
        self.last_seen = self.clock()


def check_request(request: Request, hosts: set[str], session: LocalSession) -> None:
    headers = request.headers
    mutation = request.method not in {"GET", "HEAD"}
    host = headers.getlist("host")
    if (
        request.client is None
        or request.client.host != "127.0.0.1"
        or len(host) != 1
        or host[0] not in hosts
    ):
        raise Problem(403, "Use the local workspace address.")
    origins = headers.getlist("origin")
    if ((mutation or origins) and origins != ["http://" + host[0]]) or (
        headers.get("sec-fetch-site", "none") not in {"same-origin", "none"}
    ):
        raise Problem(403, "Cross-origin requests are denied.")
    path = request.scope["path"]
    if path.startswith("/api/") and (path, request.method) != ("/api/session", "POST"):
        session.authorize(request, mutation)
    if request.method == "POST":
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise Problem(415, "A JSON object is required.")
        length = headers.get("content-length", "")
        if (
            not re.fullmatch(r"[0-9]{1,8}", length)
            or int(length) > (8 * 1024**2 if path == "/api/workspace" else 8192)
            or "transfer-encoding" in headers
        ):
            raise Problem(413, "Use a fixed-length request within the size limit.")
    elif headers.get("content-length", "0") != "0" or "transfer-encoding" in headers:
        raise Problem(422, "This request must have an empty body.")


def failure(problem: Problem) -> JSONResponse:
    return JSONResponse({"detail": problem.detail}, status_code=problem.status)


async def worker(runtime: Runtime, session: LocalSession, stop: asyncio.Event) -> None:
    next_cleanup = time.monotonic() + 86400
    while not stop.is_set():
        session.expire()
        try:
            if time.monotonic() >= next_cleanup:
                await asyncio.to_thread(runtime.cleanup)
                next_cleanup = time.monotonic() + 86400
            await asyncio.to_thread(runtime.tick)
        except Exception:
            # Database and validation errors may contain sensitive input.
            LOGGER.error("Worker unavailable. Check local storage and the database.")
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.35)
        except TimeoutError:
            pass


def create_app(
    *,
    runtime: Runtime | None = None,
    token: str | None = None,
    port: int = 3000,
    announce: Callable[[str], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
    web_root: Path = WEB_ROOT,
) -> FastAPI:
    def show_code(value: str) -> None:
        print(f"\nOpen http://127.0.0.1:{port}/\nSingle-use sign-in code: {value}\n", flush=True)

    session = LocalSession(clock, announce or show_code)
    hosts = {f"{host}:{port}" if port != 80 else host for host in ("127.0.0.1", "localhost")}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = asyncio.Event()
        task = None
        if runtime is None:
            try:
                app.state.runtime = await asyncio.to_thread(Runtime)
                await asyncio.to_thread(app.state.runtime.cleanup)
            except Exception:
                raise RuntimeError(
                    "Workspace startup failed. Check database and local state."
                ) from None
            task = asyncio.create_task(worker(app.state.runtime, session, stop))
        else:
            app.state.runtime = runtime
        session.rotate(token)
        try:
            yield
        finally:
            if task:
                stop.set()
                await task

    app = FastAPI(
        lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        try:
            check_request(request, hosts, session)
            response = await call_next(request)
        except Problem as problem:
            response = failure(problem)
        except Exception:
            LOGGER.error("Local request failed.")
            response = JSONResponse({"detail": "Local request failed."}, status_code=500)
        response.headers.update(SECURITY_HEADERS)
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Invalid request fields."}, status_code=422)

    @app.post("/api/session")
    async def sign_in(payload: Login, response: Response):
        session.exchange(payload.token)
        response.set_cookie(
            COOKIE, session.session_id, httponly=True, samesite="strict", path="/api"
        )
        return {"csrf": session.csrf}

    @app.get("/api/session")
    async def session_info():
        return {"csrf": session.csrf}

    @app.delete("/api/session", status_code=204)
    async def sign_out(response: Response):
        session.rotate()
        response.delete_cookie(COOKIE, path="/api", httponly=True, samesite="strict")

    @app.get("/api/workspace")
    def workspace_view(request: Request):
        from workbench import context, public_record

        ctx = context(app.state.runtime, request.cookies[COOKIE])
        return {"items": [public_record(item) for item in ctx.list()]}

    @app.post("/api/workspace")
    def workspace_action(request: Request, body: WorkspaceCommand):
        from workbench import context, public_record, command as execute

        ctx = context(app.state.runtime, request.cookies[COOKIE])
        result = execute(ctx, body.operation, body.data, request.headers["idempotency-key"])
        return public_record(result)

    @app.get("/api/runs")
    def list_runs():
        return app.state.runtime.list_runs()

    @app.get("/api/runs/{run_id}")
    def detail(run_id: Identifier, response: Response):
        data = app.state.runtime.detail(run_id)
        if data.get("review"):
            response.headers["ETag"] = data["review"]["etag"]
        return data

    @app.get("/api/runs/{run_id}/events")
    def events(run_id: Identifier, after: int = Query(0, ge=0, le=2**63 - 1)):
        return app.state.runtime.events(run_id, after)

    def command(request: Request, action: str, run_id: str | None, body: Payload | None = None):
        etag = None
        if action in {"edits", "decisions"}:
            tags = request.headers.getlist("if-match")
            if not tags:
                raise Problem(428, "A review ETag is required.")
            if len(tags) != 1 or not re.fullmatch(r'"[!#-~]{1,256}"', tags[0]):
                raise Problem(412, "The review has changed.")
            etag = tags[0]
        return app.state.runtime.command(
            action,
            run_id,
            body.model_dump() if body else {},
            request.headers["idempotency-key"],
            etag,
        )

    @app.post("/api/runs", status_code=202)
    def start(request: Request, body: Start):
        from workbench import context, public_record

        if not context(app.state.runtime, request.cookies[COOKIE]).enabled("demo"):
            raise Problem(403, "Enable Run lab before starting a demonstration.")
        return command(request, "start", None, body)

    @app.post("/api/runs/{run_id}/edits")
    def edit(request: Request, run_id: Identifier, body: Edit):
        return command(request, "edits", run_id, body)

    @app.post("/api/runs/{run_id}/decisions")
    def decide(request: Request, run_id: Identifier, body: Decision):
        return command(request, "decisions", run_id, body)

    @app.post("/api/runs/{run_id}/cancel")
    def cancel(request: Request, run_id: Identifier, body: Payload):
        return command(request, "cancel", run_id, body)

    @app.post("/api/runs/{run_id}/reconcile")
    def reconcile(request: Request, run_id: Identifier, body: Reconcile):
        return command(request, "reconcile", run_id, body)

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete(request: Request, run_id: Identifier):
        command(request, "delete", run_id)

    @app.get("/")
    def index():
        page = web_root / "index.html"
        if not page.is_file():
            raise Problem(503, "Build the local web client before opening the workspace.")
        return FileResponse(page)

    if (web_root / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web_root / "assets"))
    return app
