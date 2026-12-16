"""Pure, in-process part of the gateway. The runtime owns grants and accounting."""

import json
from copy import deepcopy
from hashlib import sha256

from .registry import Role, Step, Workflow


class InvalidOutput(ValueError):
    """Only a schema failure is eligible for a bounded repair."""


class Refusal(ValueError):
    """A policy refusal ends the run."""


class Gateway:
    def __init__(self, workflow: Workflow):
        self.workflow = workflow
        self._agents = {s.id: s for s in workflow.steps if s.kind == "agent"}
        self._gate = workflow.steps[-2]

    def _agent(self, step_id: str) -> tuple[Step, Role]:
        step = self._agents.get(step_id)
        if step is None or step.role not in self.workflow.bundle.roles:
            raise ValueError("unknown_agent")
        return step, self.workflow.bundle.roles[step.role]

    def preview(self) -> str:
        return self.prepare(self.workflow.steps[0].id, None)["text"]

    def _check_request(self, step: Step, role: Role, request: dict):
        # Only a reviewed request for this role can cross the boundary in 0A.
        role.require_price()
        self.workflow.check_type(step.input_type, request)
        try:
            encoded = json.dumps(
                request, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode()
        except (TypeError, ValueError):
            raise ValueError("unclassified_request") from None
        if sha256(encoded).hexdigest() != role.request_sha256:
            raise ValueError("unclassified_request")

    def prepare(self, step_id: str, payload: dict | None) -> dict:
        step, role = self._agent(step_id)
        if step.source == "input":
            if payload is not None:
                raise ValueError("fixture_only")
            payload = {"text": self.workflow.source}
        self.workflow.check_type(step.input_type, payload)
        try:
            request = self.workflow.bundle.mask(deepcopy(payload))
        except Exception:
            # Sanitise errors from the masker even if they mention the original input.
            raise ValueError("mask_failed") from None
        self._check_request(step, role, request)
        return request

    def dispatch(self, step_id: str, request: dict, scenario: str, attempt: int) -> dict:
        step, role = self._agent(step_id)
        self._check_request(step, role, request)
        if type(attempt) is not int or not 1 <= attempt <= step.max_repairs + 1:
            raise ValueError("attempt_limit")
        if scenario not in (
            "normal",
            "budget",
            "interrupt",
            "refusal",
            "repair",
            "invalid",
            "gate",
        ):
            raise ValueError("unknown_scenario")
        code = "ok"
        if step.source == "input":
            if scenario == "refusal":
                code = "refused"
            elif scenario == "invalid" or (scenario == "repair" and attempt == 1):
                code = "invalid"
        if step.id == self._gate.source and scenario == "gate":
            code = "gate"
        return {"code": code, "tokens": role.tokens, "cost": role.cost}

    def result(self, step_id: str, code: str) -> dict:
        """Reconstruct the fixed reply from its receipt, including after a restart."""
        step, role = self._agent(step_id)
        if code == "refused":
            raise Refusal("provider_refused")
        if code not in ("ok", "invalid") and not (code == "gate" and step.id == self._gate.source):
            raise ValueError("unknown_receipt")
        result = {} if code == "invalid" else role.respond(code)
        try:
            self.workflow.check_type(step.output_type, result)
        except ValueError:
            raise InvalidOutput("invalid_output") from None
        return result

    def gate(self, brief: dict) -> None:
        self.workflow.check_type(self._gate.input_type, brief)
        _, check = self.workflow.bundle.checks[self._gate.check]
        check(brief)

    def edit(self, name: str) -> dict:
        if name not in self.workflow.edits:
            raise ValueError("unknown_edit")
        brief = deepcopy(self.workflow.edits[name])
        self.gate(brief)
        return brief
