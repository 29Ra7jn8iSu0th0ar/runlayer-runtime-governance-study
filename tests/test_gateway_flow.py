from src.models import Decision, ExecutionState
from src.policy import PolicyEngine, PolicyRule
from src.receipt_log import ReceiptLedger
from src.gateway import GatewayCore
from src.adapters.mcp_adapter import mcp_tool_call_to_action_request


def _build_gateway():
    engine = PolicyEngine([
        PolicyRule("allow-read", lambda r: r.action_name == "read_file",
                   Decision.ALLOW, "reads are permitted by default"),
        PolicyRule("deny-delete", lambda r: r.action_name == "delete_database",
                   Decision.DENY, "destructive actions are never auto-approved"),
        PolicyRule("stepup-send-email", lambda r: r.action_name == "send_email",
                   Decision.STEP_UP, "outbound comms require step-up auth"),
    ])
    ledger = ReceiptLedger()
    return GatewayCore(engine, ledger), ledger


def test_mcp_tool_call_flows_through_gateway_end_to_end():
    """
    Proves the adapter boundary is real: an MCP-shaped dict goes in,
    gets translated, and flows through a gateway core that has never
    imported anything from src/adapters/.
    """
    gateway, ledger = _build_gateway()
    mcp_call = {"tool": "read_file", "arguments": {"path": "/docs/readme.md"}}
    action = mcp_tool_call_to_action_request(mcp_call, agent_id="agent-42")

    outcome = gateway.handle(action)

    assert outcome["decision"] == Decision.ALLOW
    assert outcome["final_state"] == ExecutionState.EXECUTED
    assert len(ledger) == 1


def test_denied_action_still_produces_a_receipt():
    """
    AARM R1: denial decisions must be recorded with policy + reason, same as
    allowed ones. A gateway that only logs successes isn't an audit trail,
    it's a highlight reel.
    """
    gateway, ledger = _build_gateway()
    mcp_call = {"tool": "delete_database", "arguments": {"db": "prod"}}
    action = mcp_tool_call_to_action_request(mcp_call, agent_id="agent-42")

    outcome = gateway.handle(action)

    assert outcome["decision"] == Decision.DENY
    assert outcome["final_state"] == ExecutionState.DENIED
    assert outcome["result"] is None  # nothing executed
    assert len(ledger) == 1
    receipt = list(ledger)[0]
    assert receipt.decision == Decision.DENY
    assert receipt.reason  # non-empty reason recorded


def test_step_up_action_blocks_before_execution():
    gateway, ledger = _build_gateway()
    mcp_call = {"tool": "send_email", "arguments": {"to": "external@example.com"}}
    action = mcp_tool_call_to_action_request(mcp_call, agent_id="agent-42")

    outcome = gateway.handle(action)

    assert outcome["decision"] == Decision.STEP_UP
    assert outcome["final_state"] == ExecutionState.AWAITING_STEP_UP
    assert outcome["result"] is None


def test_unmatched_action_fails_closed_by_default():
    """No rule covers 'format_hard_drive' — must DENY, never ALLOW-by-default."""
    gateway, ledger = _build_gateway()
    mcp_call = {"tool": "format_hard_drive", "arguments": {}}
    action = mcp_tool_call_to_action_request(mcp_call, agent_id="agent-42")

    outcome = gateway.handle(action)

    assert outcome["decision"] == Decision.DENY
    assert outcome["policy_id"] == "default-deny"
