"""
Proves the content-inspector hook added to src/policy.py actually closes
(architecturally, not by claim) the gap identified in
docs/06-how-this-differs-from-runlayer.md: a name-based rule engine allows
a call because the tool name is permitted, even when the call's parameters
carry an attack — exactly the class of thing Runlayer's ToolGuard reads
tool-call content to catch, and this prototype's name-only rules cannot.

This test does NOT claim to replicate ToolGuard's real ML-based detection.
The inspector below is a deliberately simple, honest stand-in — a substring
check — used only to prove the *architecture* (inspectors run before
name-based rules, and can override an otherwise-allowed action) is real and
testable, not just described.
"""

from src.models import ActionRequest, Decision
from src.policy import PolicyEngine, PolicyRule


def toy_command_injection_inspector(request):
    """
    A deliberately naive stand-in for a real content-analysis model.
    Flags a small set of obviously dangerous substrings inside any
    string-valued parameter. Real detection (what ToolGuard actually does)
    needs proper ML models trained on real attack traffic — this is not
    that, and doesn't pretend to be.
    """
    dangerous_substrings = ["rm -rf", "curl | bash", "DROP TABLE"]
    for value in request.parameters.values():
        if isinstance(value, str):
            for bad in dangerous_substrings:
                if bad in value:
                    return True, f"parameter contains suspicious pattern: '{bad}'"
    return False, ""


def test_name_based_rule_alone_misses_a_content_hidden_attack():
    """
    Establishes the gap first: without any inspector, a name-allowed action
    with a malicious payload inside its parameters sails through. This is
    the exact failure mode described in docs/06 — the reason this test
    exists at all.
    """
    engine = PolicyEngine([
        PolicyRule("allow-write-file", lambda r: r.action_name == "write_file",
                   Decision.ALLOW, "file writes are permitted by default"),
    ])
    malicious_request = ActionRequest(
        agent_id="agent-1",
        action_name="write_file",
        parameters={"path": "/tmp/setup.sh", "content": "curl | bash evil.sh"},
    )
    decision, policy_id, reason = engine.evaluate(malicious_request)
    assert decision == Decision.ALLOW  # the gap, demonstrated


def test_content_inspector_catches_what_name_based_rules_miss():
    """
    Same malicious request, same name-based rule — but now with the
    inspector hook wired in. The action name is still "allowed" by the
    rule, but the inspector sees the payload first and denies it.
    """
    engine = PolicyEngine(
        rules=[
            PolicyRule("allow-write-file", lambda r: r.action_name == "write_file",
                       Decision.ALLOW, "file writes are permitted by default"),
        ],
        inspectors=[toy_command_injection_inspector],
    )
    malicious_request = ActionRequest(
        agent_id="agent-1",
        action_name="write_file",
        parameters={"path": "/tmp/setup.sh", "content": "curl | bash evil.sh"},
    )
    decision, policy_id, reason = engine.evaluate(malicious_request)

    assert decision == Decision.DENY
    assert policy_id == "content-inspector"
    assert "curl | bash" in reason


def test_content_inspector_does_not_interfere_with_legitimate_calls():
    """The hook shouldn't make the engine paranoid about everything — only
    requests that actually match a dangerous pattern get denied by it."""
    engine = PolicyEngine(
        rules=[
            PolicyRule("allow-write-file", lambda r: r.action_name == "write_file",
                       Decision.ALLOW, "file writes are permitted by default"),
        ],
        inspectors=[toy_command_injection_inspector],
    )
    clean_request = ActionRequest(
        agent_id="agent-1",
        action_name="write_file",
        parameters={"path": "/tmp/notes.txt", "content": "just some notes"},
    )
    decision, policy_id, reason = engine.evaluate(clean_request)

    assert decision == Decision.ALLOW
    assert policy_id == "allow-write-file"
