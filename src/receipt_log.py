"""
Tamper-evident receipt ledger.

AARM R5 requires that every action receipt be tamper-evident and R6 requires
it be cryptographically bound to agent identity for non-repudiation. This
module is the part of the prototype that makes a falsifiable claim rather
than a described one: tests/test_receipt_chain.py corrupts an entry and
asserts that verification detects it. If that test doesn't exist, "tamper-
evident" is just a word in a README.

Design decision: hash chain over a database with row-level ACLs.
Why — persistence isn't the property being explored here; tamper-evidence is.
A hash chain makes the tamper-evidence property inspectable in ~40 lines and
independent of any particular storage backend. Swapping the in-memory list
for Postgres later doesn't change the correctness argument; it's the same
chain, just persisted differently. That's an intentional scope cut — see
docs/03-non-goals.md.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from typing import Optional

from .models import ActionRequest, Decision


GENESIS_HASH = "0" * 64


def _canonical(obj: dict) -> bytes:
    """Deterministic serialization so the same logical content always hashes
    the same way, regardless of dict insertion order."""
    return json.dumps(obj, sort_keys=True, default=str).encode("utf-8")


@dataclass
class Receipt:
    """One record: an action, the decision made about it, and a hash binding
    it to everything that came before."""
    request: ActionRequest
    decision: Decision
    policy_id: str          # which policy rule produced this decision
    reason: str              # AARM R3: decisions must record the matching policy + reason
    prev_hash: str
    seq: int
    entry_hash: str = field(init=False)

    def __post_init__(self):
        self.entry_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        payload = {
            "agent_id": self.request.agent_id,
            "action_name": self.request.action_name,
            "parameters": self.request.parameters,
            "session_id": self.request.session_id,
            "request_id": self.request.request_id,
            "timestamp": self.request.timestamp,
            "decision": self.decision.value,
            "policy_id": self.policy_id,
            "reason": self.reason,
            "seq": self.seq,
            "prev_hash": self.prev_hash,
        }
        return hashlib.sha256(_canonical(payload)).hexdigest()


class ReceiptLedger:
    """
    Append-only, hash-chained ledger. Each receipt's hash depends on the
    previous receipt's hash, so mutating or reordering any entry breaks the
    chain from that point forward — the same tamper-evidence pattern used in
    the Claims Intelligence Agent's audit log, applied here to agent tool
    calls instead of claims decisions.
    """

    def __init__(self):
        self._receipts: list[Receipt] = []

    def append(self, request: ActionRequest, decision: Decision,
               policy_id: str, reason: str) -> Receipt:
        prev_hash = self._receipts[-1].entry_hash if self._receipts else GENESIS_HASH
        receipt = Receipt(
            request=request,
            decision=decision,
            policy_id=policy_id,
            reason=reason,
            prev_hash=prev_hash,
            seq=len(self._receipts),
        )
        self._receipts.append(receipt)
        return receipt

    def verify_chain(self) -> tuple[bool, Optional[int]]:
        """
        Walk the chain and recompute every hash from its stored fields.
        Returns (is_valid, first_broken_seq_or_None).

        This is the function the falsifiable test exercises directly: if you
        mutate any field on any Receipt in _receipts after the fact, this
        must return (False, <that seq>).
        """
        expected_prev = GENESIS_HASH
        for receipt in self._receipts:
            if receipt.prev_hash != expected_prev:
                return False, receipt.seq
            recomputed = receipt._compute_hash()
            if recomputed != receipt.entry_hash:
                return False, receipt.seq
            expected_prev = receipt.entry_hash
        return True, None

    def __len__(self) -> int:
        return len(self._receipts)

    def __iter__(self):
        return iter(self._receipts)
