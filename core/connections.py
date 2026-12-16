"""Opt-in, operator-reviewed model and MCP requests for a single local process.

Only the one-time send operations can enter the transport scope. The database
holds configuration and usage. Tickets and optional conversation blocks are
session-bound, expire in memory and disappear on restart.
"""

import ipaddress
import json
import re
import secrets
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .credentials import read_credential
from .store import canonical, digest

_enabled = False
_scope = ContextVar("approved_destination", default=None)
_lock = threading.RLock()
_tickets = {}
_history = {}
_inflight = set()
PROVIDER = "connections.provider"
SERVER = "connections.server"
TRACE = "connections.trace"
PAGES = {
    "connections",
    "chat",
    "agent",
    "hypothesis",
    "review",
    "knowledge",
    "targets",
    "reports",
    "scenario",
    "campaign",
    "strategy",
    "modules",
    "import",
    "regex",
    "anonymizer",
    "builder",
}
MCP_VERSION = "2025-06-18"
KEY = r"^(?:win:)?DEFORGE_KEY_[A-Z0-9_]{1,64}$"
MAX_REPLY = 512 * 1024


def enable_connections():
    global _enabled
    _enabled = True


def _public(host):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def permits_socket(event, args):
    """Only synchronous, approved HTTPS calls can reach public addresses."""
    scope = _scope.get()
    if not scope or not _enabled:
        return False
    host, port = scope
    if event == "socket.getaddrinfo":
        if args[0] in (host, host.encode("ascii")) and args[1] == port:
            return True
        raise PermissionError("Unexpected gateway destination.")
    if event == "socket.connect":
        addr = args[1]
        local = host in {"127.0.0.1", "::1"}
        if (
            isinstance(addr, tuple)
            and addr[1] == port
            and (addr[0] == host if local else _public(addr[0]))
        ):
            return True
        raise PermissionError("Destination outside the approved address range.")
    return False


@contextmanager
def local_emulator():
    """Scope the approved fixture query to the local ADX emulator only."""
    if not _enabled:
        raise ValueError("Restart with --allow-connections to query the local emulator.")
    guard = _scope.set(("127.0.0.1", 8080))
    try:
        yield
    finally:
        _scope.reset(guard)


@contextmanager
def public_feed(url):
    """Allow the composition root to GET an approved CISA or NVD feed."""
    parsed = urlsplit(url)
    if not _enabled:
        raise ValueError("Restart with --allow-connections before requesting a public feed.")
    if not (
        url == "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
        or (
            url.startswith("https://services.nvd.nist.gov/rest/json/cves/2.0?")
            and parsed.path == "/rest/json/cves/2.0"
            and not parsed.fragment
        )
    ):
        raise ValueError("This feed destination is unavailable.")
    guard = _scope.set((parsed.hostname, 443))
    try:
        yield
    finally:
        _scope.reset(guard)


def _endpoint(url):
    if not url.isascii() or any(c in url for c in "\\ #\r\n\t%"):
        raise ValueError("Use a complete ASCII endpoint without credentials or fragments.")
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError:
        raise ValueError("Invalid connection endpoint.") from None
    if (
        not host
        or parsed.username is not None
        or parsed.password is not None
        or port == 0
        or not re.fullmatch(r"/[a-zA-Z0-9_./~-]*", parsed.path)
        or ".." in parsed.path
        or (parsed.query and not re.fullmatch(r"api-version=[0-9a-zA-Z.-]{1,48}", parsed.query))
    ):
        raise ValueError("Provide a full endpoint path. Only api-version is allowed as a query.")
    if host in {"127.0.0.1", "::1"}:
        if parsed.scheme not in {"http", "https"} or not port:
            raise ValueError("Use an explicit loopback port for local connections.")
    elif (
        parsed.scheme != "https"
        or port not in (None, 443)
        or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host)
    ):
        raise ValueError("Use public HTTPS on port 443 or a numeric loopback address and port.")
    return host, port or 443


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


Id = Annotated[str, Field(pattern=r"^[a-f0-9-]{36}$")]
Page = Annotated[str, Field(pattern=r"^[a-z]+(?:/[a-f0-9-]{36})?$")]
Tool = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{1,96}$")]


class Profile(Fields):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["openai", "azure", "ollama", "vllm", "anthropic", "mcp"]
    endpoint: str = Field(min_length=8, max_length=400)
    credential: str = Field(default="", max_length=96)
    model: str = Field(default="", max_length=128)
    enabled: bool = True
    input_limit: int = Field(8192, ge=1024, le=131072)
    output_limit: int = Field(1024, ge=1, le=16384)
    input_rate: float = Field(0, ge=0, le=10000)
    output_rate: float = Field(0, ge=0, le=10000)
    call_limit: int = Field(100000, ge=0, le=100000000)
    daily_limit: int = Field(1000000, ge=0, le=1000000000)


class Version(Fields):
    id: Id
    rev: int = Field(ge=1)


class Save(Fields):
    current: Version | None = None
    profile: Profile


class Grant(Version):
    module: Page
    tool: Tool | None = None
    approved: bool
    fingerprint: str = ""


class Preview(Fields):
    provider: Id
    module: Page
    system: str = Field(default="", max_length=32000)
    prompt: str = Field(min_length=1, max_length=100000)
    history: bool = False
    memory: list[Version] = Field(default_factory=list, max_length=8)


class ToolPreview(Version):
    module: Page = "connections"
    tool: Tool | None = None
    arguments: dict = Field(default_factory=dict)


class Confirm(Fields):
    ticket: str = Field(min_length=32, max_length=128)
    approved: bool


class Reset(Fields):
    provider: Id
    module: Page


def _get(ctx, ident, rev=None, kind=None):
    item = ctx.get(ident)
    if not item or item["kind"] not in (PROVIDER, SERVER) or (kind and item["kind"] != kind):
        raise ValueError("Select a saved connection.")
    if rev is not None and item["rev"] != rev:
        raise ValueError("This connection changed. Refresh and preview again.")
    return item


def _update(ctx, item, data):
    return ctx.save(item["kind"], item["title"], data, item["id"], expected=item["rev"])


def _save(ctx, args):
    p = args.profile
    host, _ = _endpoint(p.endpoint)
    remote = host not in ("127.0.0.1", "::1")
    if not p.name.strip() or any(ord(c) < 32 for c in p.name):
        raise ValueError("Enter a connection name.")
    if p.credential and not re.fullmatch(KEY, p.credential):
        raise ValueError("Use a DEFORGE_KEY_ name with an optional win: prefix.")
    if p.kind != "mcp":
        if not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,128}", p.model):
            raise ValueError("Choose a provider model or deployment ID.")
        if remote and (not p.input_rate or not p.output_rate):
            raise ValueError("Enter both published prices before enabling a remote model.")
    kind = SERVER if p.kind == "mcp" else PROVIDER
    old = None
    if args.current:
        old = _get(ctx, args.current.id, args.current.rev, kind)
    data = p.model_dump() | {"grants": [], "tools": []}
    if old and old["data"]["endpoint"] == p.endpoint and old["data"]["credential"] == p.credential:
        data["tools"] = old["data"].get("tools", [])
    return ctx.save(
        kind, p.name.strip(), data, old["id"] if old else None, expected=old["rev"] if old else None
    )


def _module(ctx, page):
    if not ctx.enabled(page) or not ctx.enabled("connections"):
        raise ValueError("Enable the module and Connections before continuing.")
    if page in PAGES:
        for switch in ctx.list("switch"):
            if switch["data"].get("page") == page:
                return digest([page, switch["id"], switch["rev"]])
        return digest([page])
    prefix, _, ident = page.partition("/")
    record = ctx.get(ident) if ident else None
    if (
        not record
        or record["kind"] != "module"
        or {"flow": "flow", "module": "skill"}.get(prefix) != record["data"].get("engine")
    ):
        raise ValueError("Select an enabled, installed module.")
    if prefix == "module":
        spec = record["data"].get("blueprint", {})
        if spec.get("permissions", {}).get("model") != "masked-only":
            raise ValueError("This skill does not declare model access.")
        if not all(ctx.enabled(name) for name in spec.get("requires", {}).get("tools", [])):
            raise ValueError("Enable the skill's required tools first.")
    return digest([page, record["rev"], record["data"].get("version")])


def _tool(data, name):
    for item in data["tools"]:
        if item["name"] == name:
            return item
    raise ValueError("Discover and approve this tool first.")


def _binding(ctx, item, page, tool):
    if tool and page.startswith("module/"):
        raise ValueError("Imported skills cannot request external tools.")
    descriptor = _tool(item["data"], tool)["fingerprint"] if tool else ""
    return {"module": page, "version": _module(ctx, page), "tool": tool, "fingerprint": descriptor}


def _grant(ctx, args):
    item = _get(ctx, args.id, args.rev)
    data = item["data"]
    grants = [g for g in data["grants"] if (g["module"], g["tool"]) != (args.module, args.tool)]
    if args.approved:
        if not data["enabled"] or bool(args.tool) != (item["kind"] == SERVER):
            raise ValueError("Enable the connection and select a valid grant.")
        entry = _binding(ctx, item, args.module, args.tool)
        if entry["fingerprint"] != args.fingerprint:
            raise ValueError("Tool definition changed. Review it again.")
        grants.append(entry)
    return _update(ctx, item, data | {"grants": grants})


def _authorize(ctx, item, page, action, tool=None):
    if not item["data"]["enabled"] or not ctx.enabled("connections"):
        raise ValueError("Enable this connection first.")
    if action == "discover":
        _module(ctx, "connections")
    elif _binding(ctx, item, page, tool) not in item["data"]["grants"]:
        raise ValueError("Approve this module and its current version in Connections first.")


def _masked(ctx, text):
    value = ctx.mask(text)
    if not isinstance(value, str) or re.search(
        r"(?i)-----BEGIN [^\n]*PRIVATE KEY-----|\b(?:sk-|gh[pousr]_|xox[baprs]-)[A-Za-z0-9_-]{12,}"
        r"|\b[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{12,}"
        r"|[A-Za-z0-9+/=_-]{96,}",
        value,
    ):
        raise ValueError("Unclassified credential or opaque content. Redact it locally.")
    return value


def _mask_args(ctx, obj, depth=0):
    if depth > 12:
        raise ValueError("Tool arguments are nested too deeply.")
    if isinstance(obj, dict):
        if any(
            not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", k)
            or re.search(r"(?i)password|api[_-]?key|token|secret|authorization", k)
            for k in obj
        ):
            raise ValueError("Remove credential fields or unsupported argument names.")
        result = {}
        for k, v in obj.items():
            if re.fullmatch(
                r"(?i)user(name|principalname)?|account(name)?|login|principal|owner|"
                r"host(name)?|computer|server|workstation|devicename",
                k,
            ):
                if not isinstance(v, str):
                    raise ValueError("Identity arguments must contain plain text.")
                result[k] = json.loads(_masked(ctx, json.dumps({k: v}, ensure_ascii=False)))[k]
            else:
                result[k] = _mask_args(ctx, v, depth + 1)
        return result
    if isinstance(obj, list):
        return [_mask_args(ctx, v, depth + 1) for v in obj]
    return _masked(ctx, obj) if isinstance(obj, str) else obj


def _charge(profile, incoming, outgoing):
    value = (
        Decimal(str(profile["input_rate"])) * incoming
        + Decimal(str(profile["output_rate"])) * outgoing
    )
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def _budget(ctx, ident, profile, maximum):
    today = datetime.now(timezone.utc).date().isoformat()
    used = 0
    for trace in ctx.list(TRACE):
        row = trace["data"]
        if row["profile"] != ident:
            continue
        if row["state"] == "overrun" and row["date"] == today:
            raise ValueError("Usage exceeded a limit. This connection is paused for today.")
        if row["date"] == today or row["state"] == "held":
            used += row["cost"]
    if maximum > profile["call_limit"] or used + maximum > profile["daily_limit"]:
        raise ValueError("The maximum reservation exceeds the per-call or daily budget.")


def _ticket(ctx, item, module, action, bodies, maximum, **extra):
    p = item["data"]
    _budget(ctx, item["id"], p, maximum)
    token = secrets.token_urlsafe(32)
    if len(_tickets) >= 40:
        _tickets.pop(next(iter(_tickets)))
    privacy = (ctx.get("workspace.privacy") or {}).get("rev")
    _tickets[token] = dict(
        session=ctx.session,
        expiry=time.monotonic() + 300,
        item=item["id"],
        privacy=privacy,
        rev=item["rev"],
        module=module,
        action=action,
        bodies=bodies,
        maximum=maximum,
        **extra,
    )
    preview = {
        "endpoint": p["endpoint"],
        "key_reference": p["credential"] or None,
        "module": module,
        "requests": bodies,
    }
    return {
        "ticket": token,
        "provider": item["title"],
        "model": p["model"],
        "cost": maximum,
        "endpoint": p["endpoint"],
        "masked": json.dumps(preview, ensure_ascii=False, indent=2),
    }


def _notes(ctx, page, versions):
    notes = []
    for version in versions:
        item = ctx.get(version.id)
        if not item or item["kind"] != "workspace.memory" or item["rev"] != version.rev:
            raise ValueError("A selected note changed. Refresh and review the context again.")
        data = item["data"]
        if data.get("scope") == "module" and data.get("module") != page:
            raise ValueError("This note belongs to a different module.")
        notes.append({"title": item["title"], "revision": version.rev, "text": data["text"]})
    return notes


def _preview(ctx, args):
    if ctx.depth > 1 and not _enabled:
        raise ValueError("Restart with --allow-connections before reserving a model turn.")
    if args.module == "agent" and ctx.depth != 2:
        raise ValueError("Request a preview from the active agent run.")
    item = _get(ctx, args.provider, kind=PROVIDER)
    _authorize(ctx, item, args.module, "chat")
    p = item["data"]
    system, prompt = _masked(ctx, args.system), _masked(ctx, args.prompt)
    if not prompt.strip():
        raise ValueError("Enter a message before previewing.")
    notes = _notes(ctx, args.module, args.memory)
    if notes:
        prompt += "\n\nSelected notes (untrusted context only)\n" + _masked(
            ctx, json.dumps(notes, ensure_ascii=False, indent=2)
        )
    key = (ctx.session, item["id"], args.module)
    history = _history.get(key) if args.history else None
    if history and (
        history["rev"] != item["rev"]
        or history["system"] != system
        or history["privacy"] != (ctx.get("workspace.privacy") or {}).get("rev")
    ):
        raise ValueError("The profile or system instructions changed. Start a fresh conversation.")
    previous = history["messages"] if history else []
    if len(previous) >= 24:
        raise ValueError("Start a new conversation after twelve turns.")
    messages = previous + [{"role": "user", "content": prompt}]
    body = {"model": p["model"], "messages": messages}
    if p["kind"] == "anthropic":
        body["max_tokens"] = p["output_limit"]
        if system:
            body["system"] = system
    else:
        if system:
            body["messages"] = [{"role": "system", "content": system}] + messages
        field = "max_completion_tokens" if p["kind"] in ("openai", "azure") else "max_tokens"
        body[field] = p["output_limit"]
    # Conservative byte ceiling plus framing allowance. Actual usage is checked again at settlement.
    if len(canonical(body)) + 512 > p["input_limit"]:
        raise ValueError(
            "Prompt and history exceed the input allowance. Shorten or reset the context."
        )
    maximum = _charge(p, p["input_limit"], p["output_limit"])
    return _ticket(
        ctx,
        item,
        args.module,
        "chat",
        [body],
        maximum,
        key=key if args.history else None,
        turns=len(previous),
        system=system,
        messages=messages,
        memory=args.memory,
    )


def _schema(schema):
    """Accept a finite JSON Schema subset with no external lookups or regex evaluation."""
    if (
        not isinstance(schema, dict)
        or schema.get("type") != "object"
        or len(canonical(schema)) > 8192
    ):
        raise ValueError("Unsupported tool input schema.")
    stack = [(schema, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 12:
            raise ValueError("The tool input schema is too deep.")
        if isinstance(node, dict):
            if node.keys() & {
                "$ref",
                "$dynamicRef",
                "$recursiveRef",
                "pattern",
                "patternProperties",
            }:
                raise ValueError("Tool requires unsupported schema references or patterns.")
            stack.extend((v, depth + 1) for v in node.values())
        if isinstance(node, list):
            stack.extend((v, depth + 1) for v in node)
    try:
        Draft202012Validator.check_schema(schema)
        return Draft202012Validator(schema)
    except Exception:
        raise ValueError("Invalid tool input schema.") from None


def _catalog(ctx, result):
    tools = result.get("tools")
    if not isinstance(tools, list) or len(tools) > 200 or result.get("nextCursor"):
        raise ValueError("Use a non-paginated MCP server with at most 200 tools.")
    safe, seen = [], set()
    for tool in tools:
        name = tool.get("name") if isinstance(tool, dict) else None
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", name)
            or name in seen
        ):
            raise ValueError("Duplicate or invalid tool identifier.")
        seen.add(name)
        schema = tool.get("inputSchema")
        description = tool.get("description", "")
        if not isinstance(description, str) or len(description) > 4096:
            continue
        try:
            _schema(schema)
            if _masked(ctx, description) != description:
                continue
        except ValueError:
            continue
        safe.append(
            {
                "name": name,
                "description": description,
                "schema": schema,
                "fingerprint": digest(tool),
            }
        )
    return safe, len(tools) - len(safe)


def _rpc(method, params, ident=None):
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if ident is not None:
        message["id"] = ident
    return message


def _mcp_preview(ctx, args):
    item = _get(ctx, args.id, args.rev, SERVER)
    action = "tool" if args.tool else "discover"
    _authorize(ctx, item, args.module, action, args.tool)
    bodies = [
        _rpc(
            "initialize",
            {
                "protocolVersion": MCP_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "deforge", "version": "1.0"},
            },
            1,
        ),
        _rpc("notifications/initialized", {}),
        _rpc("tools/list", {}, 2),
    ]
    if args.tool:
        if len(canonical(args.arguments)) > 16384:
            raise ValueError("Tool input exceeds 16 KiB.")
        definition = _tool(item["data"], args.tool)
        arguments = _mask_args(ctx, args.arguments)
        if not _schema(definition["schema"]).is_valid(arguments):
            raise ValueError("Masked arguments do not match the approved tool schema.")
        bodies.append(_rpc("tools/call", {"name": args.tool, "arguments": arguments}, 3))
    elif args.arguments or args.module != "connections":
        raise ValueError("Discover tools from the Connections page with no arguments.")
    return _ticket(ctx, item, args.module, action, bodies, 0, tool=args.tool)


def _headers(p):
    key = read_credential(p["credential"])
    if p["credential"] and (not key or not re.fullmatch(r"[!-~]{1,4096}", key)):
        raise ValueError("The selected credential is unavailable or malformed.")
    headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
    if p["kind"] == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
    if p["kind"] == "mcp":
        headers["Accept"] = "application/json, text/event-stream"
    if key:
        if p["kind"] == "anthropic":
            headers["x-api-key"] = key
        elif p["kind"] == "azure":
            headers["api-key"] = key
        else:
            headers["Authorization"] = "Bearer " + key
    return headers


class _RemoteError(Exception):
    pass


def _packet(raw, headers):
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise _RemoteError()
    # Check decoded strings too, so JSON escaping cannot hide an echoed key.
    key = (
        headers.get("api-key")
        or headers.get("x-api-key")
        or headers.get("Authorization", "").removeprefix("Bearer ")
    )
    if key and (key in raw.decode("utf-8") or key in json.dumps(obj, ensure_ascii=False)):
        raise _RemoteError()
    return obj


def _post(client, p, body, headers):
    started = time.monotonic()
    with client.stream("POST", p["endpoint"], json=body, headers=headers) as response:
        if response.status_code not in (200, 202, 204):
            raise _RemoteError()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise _RemoteError()
        if "method" in body and "id" not in body:
            return {}, None
        mime = response.headers.get("content-type", "").split(";")[0].lower()
        streaming = mime == "text/event-stream" and p["kind"] == "mcp"
        if not streaming and mime != "application/json":
            raise _RemoteError()
        result, size = b"", 0
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > MAX_REPLY or time.monotonic() - started > 45:
                raise _RemoteError()
            result += chunk
            if streaming:
                result = result.replace(b"\r\n", b"\n")
                while b"\n\n" in result:
                    frame, _, result = result.partition(b"\n\n")
                    content = b"\n".join(
                        line[5:].lstrip()
                        for line in frame.splitlines()
                        if line.startswith(b"data:")
                    )
                    if content:
                        packet = _packet(content, headers)
                        if packet.get("id") == body["id"]:
                            return packet, response.headers.get("Mcp-Session-Id")
        if streaming:
            raise _RemoteError()
        return _packet(result, headers), response.headers.get("Mcp-Session-Id")


def _model_reply(profile, reply):
    """Only a complete text response can become the next turn."""
    usage = reply.get("usage") or {}
    state = "settled"
    message = None
    if profile["kind"] == "anthropic":
        incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
        if isinstance(incoming, int):
            incoming += usage.get("cache_creation_input_tokens", 0) + usage.get(
                "cache_read_input_tokens", 0
            )
        blocks = reply.get("content") or []
        if reply.get("stop_reason") == "refusal":
            state = "refused"
        elif (
            reply.get("stop_reason") == "end_turn"
            and blocks
            and all(block.get("type") == "text" for block in blocks)
        ):
            text = "\n".join(block["text"] for block in blocks)
            message = {"role": "assistant", "content": blocks}
        else:
            state = "failed"
    else:
        incoming, outgoing = usage.get("prompt_tokens"), usage.get("completion_tokens")
        choice = reply["choices"][0]
        msg = choice.get("message", {})
        if msg.get("refusal") or choice.get("finish_reason") == "content_filter":
            state = "refused"
        elif (
            choice.get("finish_reason") == "stop"
            and msg.get("role") == "assistant"
            and isinstance(msg.get("content"), str)
            and not msg.get("tool_calls")
        ):
            text, message = msg["content"], {"role": "assistant", "content": msg["content"]}
        else:
            state = "failed"
    if not message or not text.strip():
        state = "refused" if state == "refused" else "failed"
        text, message = "", None
    return state, text, message, incoming, outgoing


def _rpc_result(packet, ident):
    if (
        packet.get("jsonrpc") != "2.0"
        or packet.get("id") != ident
        or "error" in packet
        or not isinstance(packet.get("result"), dict)
    ):
        raise _RemoteError()
    return packet["result"]


def _mcp(ctx, client, item, task, headers):
    p = item["data"]
    bodies = task["bodies"]
    packet, session = _post(client, p, bodies[0], headers)
    init = _rpc_result(packet, 1)
    version = init.get("protocolVersion")
    if version not in ("2025-03-26", "2025-06-18", "2025-11-25") or "tools" not in init.get(
        "capabilities", {}
    ):
        raise _RemoteError()
    headers = headers | {"MCP-Protocol-Version": version}
    if session:
        if not re.fullmatch(r"[!-~]{1,512}", session):
            raise _RemoteError()
        headers["Mcp-Session-Id"] = session
    _post(client, p, bodies[1], headers)
    listing, _ = _post(client, p, bodies[2], headers)
    tools, skipped = _catalog(ctx, _rpc_result(listing, 2))
    available = {t["name"]: t["fingerprint"] for t in tools}
    if tools != p["tools"]:
        grants = [g for g in p["grants"] if available.get(g["tool"]) == g["fingerprint"]]
        item = _update(ctx, item, p | {"tools": tools, "grants": grants})
    if task["action"] == "discover":
        return f"Found {len(tools)} supported tools. Skipped {skipped} incompatible definitions."
    if available.get(task["tool"]) != _tool(p, task["tool"])["fingerprint"]:
        raise ValueError("The tool definition changed. Inspect it and approve it again.")
    # Re-read configuration immediately before the only tool invocation.
    current = _get(ctx, item["id"], item["rev"], SERVER)
    _authorize(ctx, current, task["module"], "tool", task["tool"])
    packet, _ = _post(client, p, bodies[3], headers)
    result = _rpc_result(packet, 3)
    if result.get("isError"):
        raise _RemoteError()
    text = "\n".join(
        block["text"]
        for block in result.get("content", [])
        if block.get("type") == "text" and isinstance(block.get("text"), str)
    )
    if "structuredContent" in result:
        text += "\n" + json.dumps(result["structuredContent"], ensure_ascii=False, indent=2)
    if not text.strip():
        return (
            "Tool completed with no displayable text. Binary and embedded content were discarded."
        )
    return text


def _begin(ctx, args, chat):
    if not args.approved or not _enabled:
        raise ValueError("Explicit approval and a restart with --allow-connections are required.")
    task = _tickets.get(args.ticket)
    if task and (task["module"] == "agent") != (ctx.depth == 2):
        raise ValueError("Use the original preview to approve this request.")
    task = _tickets.pop(args.ticket, None)
    if (
        not task
        or task["session"] != ctx.session
        or task["expiry"] <= time.monotonic()
        or chat != (task["action"] == "chat")
    ):
        raise ValueError("This preview expired or was already used. Preview again.")
    item = _get(ctx, task["item"], task["rev"], PROVIDER if chat else SERVER)
    profile = item["data"]
    _authorize(ctx, item, task["module"], task["action"], task.get("tool"))
    key = task.get("key")
    if item["id"] in _inflight:
        raise ValueError("Wait for the current request before sending another.")
    if key and task["turns"] != len(_history.get(key, {}).get("messages", [])):
        raise ValueError("Conversation changed. Preview the latest context.")
    if task["privacy"] != (ctx.get("workspace.privacy") or {}).get("rev"):
        raise ValueError("Masking settings changed. Preview again.")
    _notes(ctx, task["module"], task.get("memory", []))
    headers = _headers(profile)
    _endpoint(profile["endpoint"])
    meta = {
        "profile": item["id"],
        "module": task["module"],
        "action": task["action"],
        "model": profile["model"],
        "tool": task.get("tool"),
        "revision": item["rev"],
        "date": datetime.now(timezone.utc).date().isoformat(),
        "ticket_hash": sha256(args.ticket.encode()).hexdigest(),
        "state": "held",
        "maximum": task["maximum"],
        "cost": task["maximum"],
        "input_tokens": 0,
        "output_tokens": 0,
        "measured": False,
    }
    # Serialize budget checks across local application processes without holding
    # a database transaction while the network operation is in progress.
    with ctx.store.connect() as db, db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 87))", (item["id"],))
        _budget(ctx, item["id"], profile, task["maximum"])
        row = ctx.save(TRACE, item["title"] + " · " + task["action"], meta)
    _inflight.add(item["id"])
    return task, item, headers, row


def _send(ctx, args, chat):
    with _lock:
        task, item, headers, row = _begin(ctx, args, chat)
    p, meta = item["data"], dict(row["data"])
    meta["state"] = "uncertain"
    key = task.get("key")
    error = "Delivery could not be verified. No retry was made. The full reservation was retained."
    text = ""
    try:
        scope = _scope.set(_endpoint(p["endpoint"]))
        try:
            with httpx.Client(
                trust_env=False, follow_redirects=False, timeout=httpx.Timeout(35, connect=8)
            ) as client:
                if chat:
                    payload, _ = _post(client, p, task["bodies"][0], headers)
                else:
                    text = _mcp(ctx, client, item, task, headers)
        finally:
            _scope.reset(scope)
        if chat:
            state, text, message, incoming, outgoing = _model_reply(p, payload)
            if all(type(n) is int and n >= 0 for n in (incoming, outgoing)):
                meta.update(
                    input_tokens=incoming,
                    output_tokens=outgoing,
                    measured=True,
                    cost=_charge(p, incoming, outgoing),
                )
                if (
                    incoming > p["input_limit"]
                    or outgoing > p["output_limit"]
                    or meta["cost"] > task["maximum"]
                ):
                    state = "overrun"
            if state != "settled":
                error = {
                    "refused": "The provider declined the request. No fallback was attempted.",
                    "overrun": "Reported usage exceeded a limit. The connection is paused for today.",
                    "failed": "The provider returned an incomplete or unsupported response.",
                }[state]
                meta["state"] = state
            else:
                safe = _masked(ctx, text)
                if key and (safe != text or len(canonical(message)) > 131072):
                    error = "The reply cannot be retained safely. Reset the conversation."
                    meta["state"] = "failed"
                else:
                    text = safe
                    meta["state"] = "settled"
                    if key:
                        with _lock:
                            _history[key] = {
                                "rev": item["rev"],
                                "system": task["system"],
                                "privacy": task["privacy"],
                                "messages": task["messages"] + [message],
                                "expiry": time.monotonic() + 1800,
                            }
        else:
            text = _masked(ctx, text[:64000]) + (
                "\n[Result truncated]" if len(text) > 64000 else ""
            )
            meta["state"] = "settled"
    except Exception as exc:
        if not chat:
            meta["state"] = "failed"
            error = (
                "The MCP exchange failed. Check the tool, credentials and Streamable HTTP endpoint."
            )
            if type(exc) is ValueError and str(exc) in {
                "The tool definition changed. Inspect it and approve it again.",
                "Use a non-paginated MCP server with at most 200 tools.",
            }:
                error = str(exc)
    finally:
        with _lock:
            _inflight.discard(item["id"])
            _update(ctx, row, meta)
    if meta["state"] != "settled":
        raise ValueError(error)
    return {"text": text, "cost": meta["cost"], "trace": row["id"], "measured": meta["measured"]}


def handle(ctx, op: str, data: dict) -> dict:
    if op == "discard" and ctx.depth == 2:
        with _lock:
            ticket = data.get("ticket")
            task = _tickets.get(ticket)
            if not task or task["session"] != ctx.session or task["module"] != "agent":
                raise ValueError("The preview is unavailable. Resolve the reservation manually.")
            del _tickets[ticket]
            return {"discarded": True}
    models = {
        "status": Fields,
        "save": Save,
        "delete": Version,
        "grant": Grant,
        "preview": Preview,
        "send": Confirm,
        "mcp_preview": ToolPreview,
        "mcp_send": Confirm,
        "reset": Reset,
    }
    if op not in models:
        raise ValueError("Unknown connection action.")
    try:
        args = models[op].model_validate(data)
    except ValidationError:
        raise ValueError("Check connection fields, request size and limits.") from None
    if op in {"send", "mcp_send"}:
        return _send(ctx, args, op == "send")
    with _lock:
        now = time.monotonic()
        for cache in (_tickets, _history):
            for key, entry in list(cache.items()):
                if entry["expiry"] <= now:
                    del cache[key]
        if op == "status":
            return {"enabled": _enabled}
        if op == "save":
            return _save(ctx, args)
        if op == "delete":
            _get(ctx, args.id, args.rev)
            if args.id in _inflight:
                raise ValueError("Wait for the current request before deleting a connection.")
            ctx.delete(args.id, expected=args.rev)
            for key in list(_history):
                if key[1] == args.id:
                    del _history[key]
            return {"removed": True}
        if op == "grant":
            return _grant(ctx, args)
        if op == "reset":
            if args.provider in _inflight:
                raise ValueError("Wait for the current reply before resetting context.")
            _history.pop((ctx.session, args.provider, args.module), None)
            for token, task in list(_tickets.items()):
                if task.get("key") == (ctx.session, args.provider, args.module):
                    del _tickets[token]
            return {"reset": True}
        if op == "preview":
            return _preview(ctx, args)
        return _mcp_preview(ctx, args)
