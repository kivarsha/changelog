"""Pure admission and plan validation; this module does not run a workflow."""

import json
import re
from dataclasses import dataclass


_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z")
_MAX_PLAN_BYTES = 16384
_LENSES = ("architecture", "design", "security", "test")
_SENSITIVE_OPTIONS = ("Data or privacy", "Money or billing", "Authentication or authorization")


class InvalidPlan(ValueError):
    pass


def form_requires_decision(body: str) -> bool:
    if not isinstance(body, str):
        raise InvalidPlan("invalid idea form")
    for heading in ("Problem", "Desired outcome", "Acceptance criteria", "Sensitive areas"):
        if len(re.findall(rf"(?m)^### {re.escape(heading)}\s*$", body)) != 1:
            raise InvalidPlan("invalid idea form")
    checked = False
    for label in _SENSITIVE_OPTIONS:
        matches = re.findall(rf"(?m)^- \[([ xX])\] {re.escape(label)}\s*$", body)
        if len(matches) != 1:
            raise InvalidPlan("invalid idea form")
        checked |= matches[0].lower() == "x"
    return checked


def admitted(actor: str, author: str, allowed_logins: frozenset[str]) -> bool:
    """Check both identities against a trusted, explicitly configured allowlist."""
    if not isinstance(allowed_logins, frozenset) or not allowed_logins:
        return False
    if not all(isinstance(login, str) and _LOGIN.fullmatch(login) for login in allowed_logins):
        return False
    if not isinstance(actor, str) or not isinstance(author, str):
        return False
    if not _LOGIN.fullmatch(actor) or not _LOGIN.fullmatch(author):
        return False
    allowed = {login.casefold() for login in allowed_logins}
    return actor.casefold() in allowed and author.casefold() in allowed


@dataclass(frozen=True)
class Plan:
    architecture: str
    design: str
    security: str
    test: str
    risk: str
    decision_needed: bool
    question: str
    options: tuple[str, ...]
    recommendation: str


def recommendation_letter(plan):
    """Resolve a published recommendation without guessing from its prose."""
    text = plan.recommendation
    labels = "ABC"[:len(plan.options)]
    prefix = re.match(r"^(?:Choose )?([ABC])(?:$|[.):](?:\s|$)|\s+[-–—]\s+)", text)
    if prefix:
        return prefix[1] if prefix[1] in labels else None
    matches = [label for label, option in zip(labels, plan.options) if option == text]
    return matches[0] if len(matches) == 1 else None


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise InvalidPlan("invalid plan")
        result[key] = value
    return result


def _text(value: object, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or len(value) > 4000:
        raise InvalidPlan("invalid plan")
    value = value.strip()
    if not value and not allow_empty:
        raise InvalidPlan("invalid plan")
    return value


def parse_plan(raw: str) -> Plan:
    """Validate untrusted model output without treating it as authorization."""
    if not isinstance(raw, str) or len(raw.encode("utf-8", errors="surrogatepass")) > _MAX_PLAN_BYTES:
        raise InvalidPlan("invalid plan")
    try:
        data = json.loads(raw, object_pairs_hook=_object)
    except (ValueError, RecursionError):
        raise InvalidPlan("invalid plan") from None
    keys = {*_LENSES, "risk", "decision_needed", "question", "options", "recommendation"}
    if not isinstance(data, dict) or set(data) != keys:
        raise InvalidPlan("invalid plan")
    lenses = {name: _text(data[name]) for name in _LENSES}
    risk = data["risk"]
    needed = data["decision_needed"]
    options = data["options"]
    if risk not in ("low", "medium", "high") or type(needed) is not bool:
        raise InvalidPlan("invalid plan")
    if risk == "high" and not needed:
        raise InvalidPlan("invalid plan")
    if not isinstance(options, list) or len(options) > 3:
        raise InvalidPlan("invalid plan")
    options = tuple(_text(option) for option in options)
    recommendation = _text(data["recommendation"], allow_empty=True)
    question = _text(data["question"], allow_empty=True)
    if needed:
        if not question.endswith("?") or question.count("?") != 1 or not options or not recommendation:
            raise InvalidPlan("invalid plan")
        if any("@" in value or "\n" in value or "\r" in value for value in (question, *options, recommendation)):
            raise InvalidPlan("invalid plan")
        for letter, option in zip("ABC", options):
            prefix = re.match(r"^([ABC])[.:)]\s+", option)
            if prefix and prefix[1] != letter:
                raise InvalidPlan("option label does not match its position")
        if len(" ".join((question, *options, recommendation)).split()) + 2 * len(options) + 18 > 60:
            raise InvalidPlan("invalid plan")
    elif question or options or recommendation:
        raise InvalidPlan("invalid plan")
    return Plan(**lenses, risk=risk, decision_needed=needed, question=question, options=options, recommendation=recommendation)


def parse_comment(body: str) -> Plan:
    """Extract the one machine-readable plan from a published comment."""
    if not isinstance(body, str) or body.count("Factory plan (v1)") != 1:
        raise InvalidPlan("invalid plan")
    for label in ("Architecture/simplicity", "Design/accessibility", "Security/privacy", "Test"):
        if len(re.findall(rf"(?m)^- \[ \] {re.escape(label)}:", body)) != 1:
            raise InvalidPlan("invalid plan")
    blocks = re.findall(r"```json\s*\n(.*?)\n```", body, re.DOTALL)
    if len(blocks) != 1:
        raise InvalidPlan("invalid plan")
    return parse_plan(blocks[0])
