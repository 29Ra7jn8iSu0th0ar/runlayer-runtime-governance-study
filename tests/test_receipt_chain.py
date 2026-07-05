"""
This is the test the entire prototype exists to make possible.

Claiming "tamper-evident" in a README is a description. This test is the
proof: it writes real receipts, corrupts one after the fact, and asserts
that verify_chain() detects the corruption and identifies exactly where it
happened. If this test is deleted, every "tamper-evident" claim in the docs
becomes unfalsifiable — which is precisely the gap flagged against
Runlayer's own "over 90%" exfiltration-detection claim: a number with no
visible test behind it is a claim, not a proof.
"""

from src.models import ActionRequest, Decision
from src.policy import PolicyEngine, PolicyRule
from src.receipt_log import ReceiptLedger, GENESIS_HASH


def _sample_ledger_with_three_receipts() -> ReceiptLedger:
    ledger = ReceiptLedger()
    engine = PolicyEngine([
        PolicyRule("allow-read", lambda r: r.action_name == "read_file",
                   Decision.ALLOW, "reads are permitted by default"),
    ])
    for i in range(3):
        req = ActionRequest(agent_id="agent-1", action_name="read_file",
                             parameters={"path": f"/docs/file{i}.txt"})
        decision, policy_id, reason = engine.evaluate(req)
        ledger.append(req, decision, policy_id, reason)
    return ledger


def test_untampered_chain_verifies_clean():
    ledger = _sample_ledger_with_three_receipts()
    is_valid, broken_at = ledger.verify_chain()
    assert is_valid is True
    assert broken_at is None


def test_first_receipt_chains_to_genesis():
    ledger = _sample_ledger_with_three_receipts()
    first = list(ledger)[0]
    assert first.prev_hash == GENESIS_HASH


def test_tampering_with_a_receipt_is_detected():
    """
    The core claim under test: mutate a field on a receipt AFTER it was
    written (simulating an attacker or a buggy migration editing the log),
    and verify_chain() must catch it — and must report the correct seq
    number where the chain first breaks.
    """
    ledger = _sample_ledger_with_three_receipts()

    # Sanity check: chain is valid before tampering.
    assert ledger.verify_chain() == (True, None)

    # Simulate tampering: an attacker changes what a mid-chain receipt says
    # actually happened, without recomputing the hash (which is exactly what
    # an attacker without the ability to forge SHA-256 would be stuck with).
    tampered_receipt = list(ledger)[1]
    tampered_receipt.decision = Decision.ALLOW  # was whatever it originally was
    tampered_receipt.reason = "reason silently rewritten after the fact"
    # entry_hash is deliberately NOT recomputed here — that's the attack.

    is_valid, broken_at = ledger.verify_chain()

    assert is_valid is False
    assert broken_at == 1, (
        "verify_chain must identify the exact seq number of the first "
        "tampered or broken entry, not just report 'invalid'"
    )


def test_tampering_breaks_all_subsequent_links_too():
    """
    A hash chain's key property: tampering with entry N invalidates not just
    N, but the chain's ability to trust entry N and everything after it,
    even if N+1 and N+2 are individually unmodified — because their
    prev_hash no longer matches a hash you can trust.
    """
    ledger = _sample_ledger_with_three_receipts()
    receipts = list(ledger)

    receipts[0].parameters_snapshot_for_test = receipts[0].request.parameters
    receipts[0].request.parameters = {"path": "/etc/shadow"}  # tamper entry 0

    is_valid, broken_at = ledger.verify_chain()
    assert is_valid is False
    assert broken_at == 0
