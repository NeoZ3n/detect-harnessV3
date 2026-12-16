"""Offline print-room sample. All names and credentials are synthetic."""

import re
import unicodedata
from pathlib import Path
from types import MappingProxyType

from core.registry import Bundle, Role

_MARKERS = {
    "Mira Example": "[PERSON_1]",
    "mira@example.invalid": "[EMAIL_1]",
    "press-07": "[HOST_1]",
    "DEMO_ONLY_381": "[SECRET_1]",
}
_SENSITIVE = re.compile(
    r"@|\b(?:password|passwd|token|api[ _-]?key|secret|authorization|bearer)\b"
    r"|\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b",
    re.IGNORECASE,
)


def mask(payload: dict) -> dict:
    # Both authorized input types have only string fields. The gateway also
    # compares the entire result with a pinned digest, including paths.
    for key, value in payload.items():
        for marker, alias in _MARKERS.items():
            value = value.replace(marker, alias)
        payload[key] = value
    return payload


def reviewable(brief: dict) -> None:
    actions = set()
    for index, value in enumerate([brief["summary"], *brief["actions"]]):
        if any(unicodedata.category(c).startswith("C") for c in value):
            raise ValueError("control_character")
        normalized = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
        if _SENSITIVE.search(normalized) or any(m.casefold() in normalized for m in _MARKERS):
            raise ValueError("sensitive_text")
        if index:
            if normalized in actions:
                raise ValueError("duplicate_action")
            actions.add(normalized)


def _reader(code: str) -> dict:
    return {"status": "The proof is ready.", "next_action": "Review the blue margin at 14:00."}


def _writer(code: str) -> dict:
    actions = ["Review the blue margin at 14:00."]
    if code == "gate":
        actions.append(actions[0].upper())
    return {"summary": "The proof is ready for review.", "actions": actions}


_NOTE, _FACTS, _BRIEF = "handoff.note@1", "handoff.facts@1", "handoff.brief@1"

BUNDLE = Bundle(
    directory=Path(__file__).resolve().parent,
    namespace="handoff",
    major=1,
    title="Print room handoff",
    # SHA-256 over the three binary SHA-256 digests in registry.load order.
    data_sha256="6412be1c6643f2ffd9e5988c702d0c72fdb872b15d7f2d73ff1a9bd0959b0688",
    roles=MappingProxyType(
        {
            "reader": Role(
                _NOTE,
                _FACTS,
                200,
                400,
                "6bd59e230a20b371c211a054083bcde625f1fb35450d867a53c69dc006463a71",
                _reader,
            ),
            "writer": Role(
                _FACTS,
                _BRIEF,
                300,
                600,
                "f0453612d809d8b5e58d5638d6813737f99749eacda914fa9122a83584ebb5f5",
                _writer,
            ),
        }
    ),
    checks=MappingProxyType({"reviewable": (_BRIEF, reviewable)}),
    mask=mask,
    edits=("compose", "edit"),
)
