"""
Core types for the runtime governance prototype.

Design note: these types are intentionally protocol-agnostic. An ActionRequest
does not know whether it originated from MCP, an OpenAI function call, or a
custom agent framework. Protocol-specific concerns live entirely in
src/adapters/ — the gateway core never imports from an adapter.

Why this matters: AARM (aarm.dev/spec) defines runtime governance as a
property that must hold "regardless of the underlying model, framework, or
environment." If this code only worked for MCP, it would be evidence of
protocol-specific thinking, not runtime-governance thinking. The adapter
boundary is the whole point.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum


class Decision(str, Enum):
    """
    The five authorization decisions defined by AARM R3 (intent-aware policy
    evaluation). Deliberately not just allow/deny — MODIFY and STEP_UP and
    DEFER are what separate a real policy engine from an if-statement.
    """
    ALLOW = "allow"
    DENY = "deny"
    MODIFY = "modify"      # action permitted, but with parameters altered by policy
    STEP_UP = "step_up"    # requires additional authorization before proceeding
    DEFER = "defer"        # requires async human approval before proceeding


class ExecutionState(str, Enum):
    """
    Valid states for an action moving through the gateway. Modeled as an
    explicit state machine (not just a status string) so that illegal
    transitions are a programming error the type system can catch, not a
    runtime surprise.

    Hypothesis this validates: runtime policy enforcement is easier to reason
    about — and easier to audit — when execution is modeled as a deterministic
    state machine with an explicit, closed set of transitions, rather than as
    imperative code with implicit control flow.
    """
    RECEIVED = "received"                # action request has entered the gateway
    CONTEXT_ACCUMULATED = "context_accumulated"  # AARM R2: history/session context attached
    POLICY_EVALUATED = "policy_evaluated"        # AARM R3: a Decision has been reached
    AWAITING_STEP_UP = "awaiting_step_up"        # blocked pending stronger auth
    AWAITING_APPROVAL = "awaiting_approval"      # blocked pending human approval (DEFER)
    EXECUTED = "executed"                # action was actually performed downstream
    DENIED = "denied"                    # action was blocked, terminal state
    FAILED = "failed"                    # execution attempted but the tool call errored


# The only legal transitions. Anything not in this set is rejected by
# GatewayCore.transition() — see gateway.py. This is the "boring, predictable,
# easy to verify" property from the engineering-reflection philosophy: the
# whole state machine fits in one table you can read in ten seconds.
LEGAL_TRANSITIONS: dict[ExecutionState, set[ExecutionState]] = {
    ExecutionState.RECEIVED: {ExecutionState.CONTEXT_ACCUMULATED},
    ExecutionState.CONTEXT_ACCUMULATED: {ExecutionState.POLICY_EVALUATED},
    ExecutionState.POLICY_EVALUATED: {
        ExecutionState.EXECUTED,          # Decision.ALLOW or Decision.MODIFY
        ExecutionState.DENIED,            # Decision.DENY
        ExecutionState.AWAITING_STEP_UP,  # Decision.STEP_UP
        ExecutionState.AWAITING_APPROVAL, # Decision.DEFER
    },
    ExecutionState.AWAITING_STEP_UP: {ExecutionState.EXECUTED, ExecutionState.DENIED},
    ExecutionState.AWAITING_APPROVAL: {ExecutionState.EXECUTED, ExecutionState.DENIED},
    # EXECUTED -> FAILED: added after docs/04-tradeoffs.md and docs/05-open-questions.md
    # both flagged that a tool call failing post-ALLOW had nowhere to go. Before this line,
    # ExecutionState.FAILED existed in the enum but was structurally unreachable — a real
    # bug, not just an unimplemented feature. See src/gateway.py for what triggers it.
    ExecutionState.EXECUTED: {ExecutionState.FAILED},
    ExecutionState.DENIED: set(),     # terminal
    ExecutionState.FAILED: set(),     # terminal
}


@dataclass
class ActionRequest:
    """
    A protocol-agnostic representation of "an agent wants to do something."
    An MCP tool call gets translated into one of these by the MCP adapter;
    a hypothetical OpenAI-function-call adapter would produce the same shape.
    """
    agent_id: str                 # AARM R6: identity binding — who is asking
    action_name: str              # e.g. "send_email", "read_file", "query_db"
    parameters: dict = field(default_factory=dict)
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=time.time)
    stated_intent: str | None = None  # optional: what the agent claims this session is for
                                       # (used by R7 semantic-distance / intent-drift checks)
