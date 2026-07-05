"""
Minimal policy engine.

Explicitly out of scope: a policy language, rule prioritization, conflict
resolution, or dynamic policy hot-reload — see docs/03-non-goals.md. This
engine exists to make Decision.* reachable end-to-end, not to be a product.

Why a rule list instead of a DSL: the hypothesis under test is about the
state machine and the tamper-evident receipt chain, not about policy
expressiveness. A DSL would be a second, unrelated hypothesis smuggled into
the same prototype. Keeping this dumb on purpose is a scope decision, not a
skill gap.

CONTENT INSPECTORS — added after comparing this prototype against Runlayer's
actual product (see docs/06-how-this-differs-from-runlayer.md). The rules
below only ever match on `action_name` — they cannot see what's inside a
call's parameters. That's the exact gap between this prototype and something
like ToolGuard, which reads the content of a call, not just its name. Rather
than fake a content-analysis model I don't have, this file adds the
composition point such a model would plug into: a `ContentInspector` is any
callable that looks at the full request and can flag it as suspicious before
name-based rules even run. tests/test_content_inspector.py proves the hook
actually works with a toy inspector — it is not just a docstring promise.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .models import ActionRequest, Decision


@dataclass
class PolicyRule:
    policy_id: str
    matches: Callable[[ActionRequest], bool]
    decision: Decision
    reason: str


# A ContentInspector looks at the full request (name AND parameters) and
# returns (is_suspicious, reason). This is deliberately just a function
# signature, not an implementation — plugging in a real one (an ML
# classifier, a regex library, a call to an external scanning service) is
# exactly the kind of harder problem this prototype scopes out, while still
# making room for it architecturally.
ContentInspector = Callable[[ActionRequest], tuple[bool, str]]


class PolicyEngine:
    def __init__(self, rules: list[PolicyRule], inspectors: list[ContentInspector] | None = None):
        self._rules = rules
        self._inspectors = inspectors or []

    def evaluate(self, request: ActionRequest) -> tuple[Decision, str, str]:
        """
        AARM R3: intent-aware policy evaluation. Returns (decision, policy_id,
        reason) — a decision without a matching reason isn't AARM-conformant,
        it's just an if-statement with extra steps.

        Content inspectors run FIRST, before name-based rules. This ordering
        matters: an action whose name would otherwise be allowed can still be
        denied because of what's actually inside it — the exact class of
        attack a name-only rule engine structurally cannot catch.

        Fail-closed by design: if no rule matches, the default is DENY, not
        ALLOW. This directly answers one of the open engineering questions
        from docs/01-problem-thesis.md — "should policy evaluation fail open
        or fail closed?" — with an actual, testable default rather than a
        rhetorical question.
        """
        for inspector in self._inspectors:
            is_suspicious, reason = inspector(request)
            if is_suspicious:
                return Decision.DENY, "content-inspector", reason

        for rule in self._rules:
            if rule.matches(request):
                return rule.decision, rule.policy_id, rule.reason
        return (
            Decision.DENY,
            "default-deny",
            f"No policy rule matched action '{request.action_name}'; "
            f"failing closed per AARM fail-closed default.",
        )
