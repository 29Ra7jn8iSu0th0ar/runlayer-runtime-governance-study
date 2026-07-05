"""
Proves the fix for the gap flagged in docs/04-tradeoffs.md and
docs/05-open-questions.md: a tool call that fails after being ALLOWed must
be distinguishable from one that succeeded, and that failure must be
recorded in the tamper-evident chain, not just returned as None.
"""

from src.models import Decision, ExecutionState
from src.policy import PolicyEngine, PolicyRule
from src.receipt_log import ReceiptLedger
from src.gateway import GatewayCore
from src.adapters.mcp_adapter import mcp_tool_call_to_action_request


def _failing_executor(request):
    raise RuntimeError(f"downstream tool '{request.action_name}' is unreachable")


def test_executor_failure_transitions_to_failed_state():
    engine = PolicyEngine([
        PolicyRule("allow-all", lambda r: True, Decision.ALLOW, "test rule"),
    ])
    ledger = ReceiptLedger()
    gateway = GatewayCore(engine, ledger, executor=_failing_executor)

    action = mcp_tool_call_to_action_request(
        {"tool": "send_email", "arguments": {}}, agent_id="agent-1"
    )
    outcome = gateway.handle(action)

    assert outcome["final_state"] == ExecutionState.FAILED
    assert outcome["result"] is None


def test_execution_failure_is_recorded_as_a_second_tamper_evident_receipt():
    engine = PolicyEngine([
        PolicyRule("allow-all", lambda r: True, Decision.ALLOW, "test rule"),
    ])
    ledger = ReceiptLedger()
    gateway = GatewayCore(engine, ledger, executor=_failing_executor)

    action = mcp_tool_call_to_action_request(
        {"tool": "send_email", "arguments": {}}, agent_id="agent-1"
    )
    outcome = gateway.handle(action)

    # Two receipts: the original authorization decision, and the failure outcome.
    assert len(ledger) == 2
    receipts = list(ledger)
    assert receipts[0].policy_id == "allow-all"
    assert receipts[1].policy_id == "execution-failed"
    assert "unreachable" in receipts[1].reason

    # The failure receipt is chained onto the first — tampering with either
    # is still detectable by the same mechanism as any other receipt.
    is_valid, broken_at = ledger.verify_chain()
    assert is_valid is True

    # And the outcome dict actually surfaces the failure receipt's hash,
    # not just the original decision's hash.
    assert outcome["failure_receipt_hash"] == receipts[1].entry_hash
    assert outcome["failure_receipt_hash"] != outcome["receipt_hash"]


def test_successful_execution_has_no_failure_receipt():
    """Sanity check: the happy path shouldn't grow a spurious second receipt."""
    engine = PolicyEngine([
        PolicyRule("allow-all", lambda r: True, Decision.ALLOW, "test rule"),
    ])
    ledger = ReceiptLedger()
    gateway = GatewayCore(engine, ledger)  # default stub executor, does not raise

    action = mcp_tool_call_to_action_request(
        {"tool": "read_file", "arguments": {}}, agent_id="agent-1"
    )
    outcome = gateway.handle(action)

    assert outcome["final_state"] == ExecutionState.EXECUTED
    assert outcome["failure_receipt_hash"] is None
    assert len(ledger) == 1
