"""
Runtime Gateway core.

This is deliberately protocol-agnostic — it has no knowledge of MCP, OpenAI
function-calling, or any other tool-call format. It only knows ActionRequest.
Protocol translation happens in src/adapters/; see mcp_adapter.py for the
concrete instantiation used in tests/test_gateway_flow.py.

Architecture pattern: this is AARM's "Protocol Gateway" reference
architecture (aarm.dev/spec, Section on implementation architectures) —
Runlayer's own public description of intercepting "tool calls, resource
fetches, and auth headers" before requests reach downstream systems matches
this pattern. The gateway core here implements that pattern generically;
the MCP adapter is one possible front door onto it, not the architecture
itself. If MCP were replaced by a different protocol tomorrow, this file
would not need to change — only the adapter would.
"""

from __future__ import annotations

from .models import ActionRequest, Decision, ExecutionState, LEGAL_TRANSITIONS
from .policy import PolicyEngine
from .receipt_log import ReceiptLedger, Receipt


class IllegalStateTransition(Exception):
    pass


# Which ExecutionState each Decision leads to, coming out of POLICY_EVALUATED.
DECISION_TO_STATE = {
    Decision.ALLOW: ExecutionState.EXECUTED,
    Decision.MODIFY: ExecutionState.EXECUTED,
    Decision.DENY: ExecutionState.DENIED,
    Decision.STEP_UP: ExecutionState.AWAITING_STEP_UP,
    Decision.DEFER: ExecutionState.AWAITING_APPROVAL,
}


class GatewayCore:
    def __init__(self, policy_engine: PolicyEngine, ledger: ReceiptLedger,
                 executor: "callable | None" = None):
        self._policy = policy_engine
        self._ledger = ledger
        # executor: the function that actually performs the downstream action
        # once a request reaches EXECUTED. In this prototype it's a stub —
        # real execution against a live tool is out of scope (see non-goals).
        self._executor = executor or (lambda req: {"stub": "executed", "action": req.action_name})

    @staticmethod
    def _transition(state: ExecutionState, target: ExecutionState) -> ExecutionState:
        if target not in LEGAL_TRANSITIONS[state]:
            raise IllegalStateTransition(f"{state} -> {target} is not a legal transition")
        return target

    def handle(self, request: ActionRequest) -> dict:
        """
        Drives one ActionRequest through the full AARM-aligned lifecycle:
        RECEIVED -> CONTEXT_ACCUMULATED -> POLICY_EVALUATED -> (terminal or blocked)

        Returns a dict describing the outcome — final state, decision, and
        the Receipt that was written for it. The Receipt is written
        regardless of outcome, including DENY: AARM R1 explicitly requires
        that "no fail-open mode bypasses policy evaluation" and that denial
        decisions are recorded with policy + reason, same as allowed ones.
        """
        state = ExecutionState.RECEIVED

        # AARM R2: context accumulation. In this prototype, "context" is just
        # the session_id already on the request — a real implementation would
        # attach prior-turn history here. Stubbed intentionally; see non-goals.
        state = self._transition(state, ExecutionState.CONTEXT_ACCUMULATED)

        decision, policy_id, reason = self._policy.evaluate(request)
        state = self._transition(state, ExecutionState.POLICY_EVALUATED)

        # AARM R5/R6: write the receipt BEFORE taking any downstream action.
        # This ordering is itself a design decision worth stating explicitly:
        # if execution happened before the receipt was durably written, a
        # crash between the two would leave an action with no record of it —
        # exactly the blind spot AARM exists to close.
        receipt: Receipt = self._ledger.append(request, decision, policy_id, reason)

        next_state = DECISION_TO_STATE[decision]
        state = self._transition(state, next_state)

        result = None
        failure_receipt_hash = None
        if state == ExecutionState.EXECUTED:
            try:
                result = self._executor(request)
            except Exception as exc:
                # Closes a gap flagged in docs/04-tradeoffs.md and
                # docs/05-open-questions.md: before this, a tool call failing
                # after being ALLOWed had no distinct record from one that
                # succeeded. The original authorization receipt above already
                # recorded the decision to execute — this second receipt
                # records what actually happened when execution was
                # attempted, chained onto the same ledger so the failure is
                # just as tamper-evident as the decision was.
                state = self._transition(state, ExecutionState.FAILED)
                failure_receipt = self._ledger.append(
                    request, decision, policy_id="execution-failed",
                    reason=f"Tool execution raised: {exc!r}",
                )
                failure_receipt_hash = failure_receipt.entry_hash

        return {
            "request_id": request.request_id,
            "final_state": state,
            "decision": decision,
            "policy_id": policy_id,
            "reason": reason,
            "receipt_hash": receipt.entry_hash,
            "failure_receipt_hash": failure_receipt_hash,
            "result": result,
        }
