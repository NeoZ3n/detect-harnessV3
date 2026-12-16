"""Local text redaction. Review the resulting payload before any external transfer."""

import hmac
import ipaddress
import json
import time
from hashlib import sha256

import regex

_FIELDS = r"password|passwd|pwd|secret|client[_-]?secret|token|authorization|access[_-]?token|refresh[_-]?token|api[_-]?key|signature|sig|sessionid|user(?:name|principalname)?|targetusername|subjectusername|account(?:name)?|login|principal|owner|host|hostname|devicename|computer|server|workstation"
_PAIR = regex.compile(
    rf"""(?P<prefix>\b(?P<key>{_FIELDS})["']?\s*[:=]\s*)"""
    r"""(?P<value>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|[^\s,;}&]+)""",
    regex.I,
)
_IDENTITY = regex.compile(_FIELDS, regex.I)
_MARKER = r"\[(?:EMAIL|LOCAL|IP|SECRET|USER|HOST)_[0-9a-f]{8}\]"
_OPAQUE = regex.compile(
    r"(?i)-----BEGIN [^\n]*PRIVATE KEY|data:[^;\s]+;base64,|[A-Za-z0-9+/]{480,}"
)
_SECRET = regex.compile(
    r"\b(?:Bearer|Basic)\s+[a-z0-9._~+/=-]{4,}|\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA)[a-z0-9._-]{10,}|\beyJ[a-z0-9_=-]+\.[a-z0-9_=-]+\.[a-z0-9_=-]+",
    regex.I,
)
_EMAIL = regex.compile(r"\b[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b", regex.I)
_PATH = regex.compile(
    r"""(?P<prefix>[/\\](?:users|home|documents and settings)[/\\]+)(?P<person>[^/\\\r\n"']{1,100})""",
    regex.I,
)
_ADDRESS = regex.compile(
    r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])|(?<![\w:])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])",
    regex.I,
)
_HOST = regex.compile(r"\b[\w.-]+\.(?:internal|corp|lan|local|intranet)\b", regex.I)


def _label(key):
    key = key.casefold()
    if any(t in key for t in ("user", "account", "login", "principal", "owner")):
        return "USER"
    if key in ("host", "computer", "devicename", "hostname", "workstation", "server"):
        return "HOST"
    return "SECRET"


def redact(value: str, terms: list[str], salt: bytes) -> str:
    if not isinstance(value, str) or len(value) > 1_000_000 or "\0" in value:
        raise ValueError("Use plain text under one million characters.")
    if len(value) > 0 and _OPAQUE.search(value):
        raise ValueError("Remove keys or encoded content before preparing a request.")

    # Match literals once, longest first, without rewriting existing markers.
    dictionary = (
        regex.compile(
            _MARKER
            + "(*SKIP)(*F)|"
            + "|".join(regex.escape(t) for t in sorted(terms, key=len, reverse=True) if t),
            regex.I,
        )
        if any(terms)
        else None
    )
    deadline = time.monotonic() + 3.0

    def tag(label, raw):
        if regex.fullmatch(_MARKER, raw):
            return raw
        token = hmac.new(salt, raw.casefold().encode(), sha256).hexdigest()[:8]
        return f"[{label}_{token}]"

    def field(m):
        raw = m["value"]
        quote = raw[0] if len(raw) >= 2 and raw[0] in ("'", '"') and raw[-1] == raw[0] else ""
        return m["prefix"] + quote + tag(_label(m["key"]), raw[1:-1] if quote else raw) + quote

    def addr(m):
        try:
            ip = ipaddress.ip_address(m[0])
        except ValueError:
            return m[0]
        return tag("IP", m[0]) if not ip.is_global else m[0]

    def sub(pattern, replace, text):
        timeout = deadline - time.monotonic()
        if timeout <= 0:
            raise TimeoutError
        return pattern.sub(replace, text, timeout=timeout)

    def plain(text):
        if _OPAQUE.search(text) or "\0" in text:
            raise ValueError("Remove keys or encoded content before preparing a request.")
        text = sub(_SECRET, lambda m: tag("SECRET", m[0]), text)
        text = sub(_PAIR, field, text)
        text = sub(_EMAIL, lambda m: tag("EMAIL", m[0]), text)
        text = sub(_PATH, lambda m: m["prefix"] + tag("USER", m["person"]), text)
        text = sub(_ADDRESS, addr, text)
        text = sub(_HOST, lambda m: tag("HOST", m[0]), text)
        if dictionary:
            text = sub(dictionary, lambda m: tag("LOCAL", m[0]), text)
        return text

    def structured(obj, depth):
        if depth > 32:
            raise ValueError("Reduce the nesting depth of the input.")
        if isinstance(obj, dict):
            output = {}
            for key, child in obj.items():
                if _IDENTITY.fullmatch(key):
                    raw = child if isinstance(child, str) else json.dumps(child, ensure_ascii=False)
                    output[key] = tag(_label(key), raw)
                else:
                    masked_key = plain(key)
                    if masked_key in output:
                        raise ValueError("Multiple field names map to the same masked value.")
                    output[masked_key] = structured(child, depth + 1)
            return output
        if isinstance(obj, list):
            return [structured(child, depth + 1) for child in obj]
        return plain(obj) if isinstance(obj, str) else obj

    try:
        if value.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                pass
            else:
                masked = structured(parsed, 0)
                if masked == parsed:
                    return value
                return json.dumps(masked, ensure_ascii=False, allow_nan=False, indent=2)
        return plain(value)
    except TimeoutError:
        raise ValueError("Masking exceeded its time limit. Reduce the input.") from None
