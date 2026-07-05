# Tradeoffs

**Status:** Engineering Exploration

Every decision in `03-proposed-architecture.md` explains *why* it was made. This document exists to do the thing that's easy to skip: state what each decision actually costs, and name the conditions under which it would be the wrong call. A tradeoff you can't articulate a downside for probably isn't a real tradeoff — it's just a preference stated with confidence.

---

## 1. Hash-chained receipts vs. a database with row-level ACLs and signatures

| | |
|---|---|
| **What we gain** | Tamper-evidence is inspectable in ~100 lines, independent of storage backend. The correctness argument doesn't depend on trusting a database's access control configuration — it depends on SHA-256, which is a much smaller thing to trust. |
| **What we give up** | No actual durability. No concurrent-writer support. No query interface — finding "every receipt for agent X" means a linear scan, not an indexed lookup. A real system needs all three of these. |
| **Wrong choice when** | At real production volume, a single in-memory, single-writer chain becomes a serialization bottleneck. This is a genuinely open question I flagged in `01-problem-statement.md` and didn't resolve: does correctness under concurrent writers require sharding by session_id, a different chaining strategy (e.g. a Merkle tree instead of a linear chain), or accepting a coordinator process as a bottleneck by design? I don't know the answer yet. |

---

## 2. Fail-closed default (unmatched actions are denied) vs. fail-open

| | |
|---|---|
| **What we gain** | No action executes without an explicit policy decision behind it. This is the direct, testable answer to AARM R1's "no fail-open mode bypasses policy evaluation." |
| **What we give up** | Availability. If the policy engine itself has a bug, an incomplete rule set, or crashes mid-evaluation, fail-closed means the *default* behavior is to block legitimate business operations, not just malicious ones. A support agent that legitimately needs to call a tool nobody wrote a rule for gets denied, indistinguishable from an attack. |
| **Wrong choice when** | In a system where the cost of a false denial (blocked legitimate work, escalations, angry users) meaningfully exceeds the cost of a false allow for some specific low-risk action class. AARM's own answer is that fail-closed is the correct default for security-relevant systems — but "correct default" doesn't mean "correct for every single action type," and a real system probably needs per-action-class fail behavior, not one global switch. This prototype only implements the global switch. |

---

## 3. In-memory ledger vs. persistent storage (Postgres, event log, etc.)

| | |
|---|---|
| **What we gain** | The tamper-evidence property is testable in isolation, with zero infrastructure dependency. Anyone can clone this repo and run the test suite in seconds with no setup. |
| **What we give up** | Everything written disappears when the process exits. This is not a prototype of a usable audit system — it's a prototype of the *mechanism* a usable audit system would need. |
| **Wrong choice when** | Immediately, for anything beyond this exercise. This isn't really a debatable tradeoff — it's a scope cut I'm being explicit about so nobody mistakes "the hash-chain logic is sound" for "this is deployable." |

---

## 4. Protocol-agnostic gateway core + MCP as a pluggable adapter vs. an MCP-native implementation

| | |
|---|---|
| **What we gain** | `src/gateway.py`, `src/models.py`, `src/policy.py`, and `src/receipt_log.py` have zero imports from `src/adapters/` — verifiable with a plain `grep`, not just asserted in prose. A second adapter (OpenAI function-calling, a custom framework) could be added without touching the core. This matches AARM's own requirement that conformance hold "regardless of the underlying model, framework, or environment." |
| **What we give up** | Genericity has a cost: the adapter boundary means the core can't take advantage of anything MCP-specific that might actually matter — MCP's own auth headers, resource URIs, or session semantics aren't modeled anywhere in `ActionRequest`. A real implementation might need protocol-specific context that a fully generic core can't represent without becoming protocol-specific again. |
| **Wrong choice when** | If it turns out there's fundamentally nothing to govern *except* MCP for the foreseeable future, building for a hypothetical second protocol is speculative generality — solving a problem that may never come up, at the cost of a real design constraint today. I think the bet is worth it given how young MCP is, but it's a bet, not a certainty. |

---

## 5. Hard-coded policy predicates vs. a policy language / DSL

| | |
|---|---|
| **What we gain** | Zero time spent on parser design, syntax decisions, or a rule-conflict-resolution model — all of which are real, hard, separate problems. This kept the prototype small enough to actually finish and test properly. |
| **What we give up** | Nobody without Python access can write or audit a policy. In a real enterprise deployment, the people who need to define "which agents can email external addresses" are very unlikely to be the same people who can safely edit `src/policy.py`. |
| **Wrong choice when** | The moment non-engineers need to define or audit policy — which, realistically, is immediately in any actual enterprise deployment. This is one of the biggest gaps between this prototype and a real system, and I'm not pretending otherwise. |

---

## 6. Receipt written before execution vs. execution then logging

| | |
|---|---|
| **What we gain** | No window where an action can execute with zero record of it — a crash between "decided" and "did" can't produce an un-audited action. |
| **What we give up** | If the executor then fails or times out, the receipt already claims a decision was made and (for ALLOW/MODIFY) that execution was attempted — but the receipt doesn't currently distinguish "we decided to execute and it succeeded" from "we decided to execute and the tool call itself failed." `ExecutionState.FAILED` exists in the state machine but nothing in the current prototype actually transitions into it. |
| **Update (closed):** `GatewayCore.handle()` now catches executor exceptions, transitions `EXECUTED -> FAILED`, and appends a second tamper-evident receipt (`policy_id="execution-failed"`) recording what happened. See `tests/test_execution_failure.py`. The gap below is left as originally written, since the honest record of finding and fixing it is worth more than a silently updated paragraph. |
| **Wrong choice when** | This is more an incomplete implementation than a wrong tradeoff — the ordering decision is right, but the receipt schema needs a follow-up field (or a second receipt) recording actual execution outcome, not just the authorization decision. I noticed this gap while writing this document, not before. |

---

## 7. All five AARM decisions (ALLOW/DENY/MODIFY/STEP_UP/DEFER) vs. a simpler ALLOW/DENY binary

| | |
|---|---|
| **What we gain** | Matches what AARM R3 actually specifies, and matches real-world governance needs — a lot of real policy decisions aren't binary (send this email, but redact the attachment; allow this query, but only after a human signs off). |
| **What we give up** | Complexity. `STEP_UP` and `DEFER` both introduce blocked, resumable execution states — and this prototype defines the state machine transitions for resuming them but never implements *what triggers* the resumption. There's no code path that actually re-enters `AWAITING_APPROVAL` and moves it to `EXECUTED` once a human approves something. That's a real, acknowledged gap, not an oversight I'm hiding. |
| **Wrong choice when** | If the actual product surface only ever needs allow/deny, implementing three additional states that are structurally present but functionally incomplete is worse than not having them — half-implemented complexity is a liability, not a strength. I judged the five-decision model as worth the incompleteness here because *demonstrating* the shape of the problem seemed more valuable than a fully-working two-state system, but it's a real judgment call, not an obvious one. |

---

## The pattern across all seven of these

Every one of these tradeoffs points the same direction: this prototype optimizes for **provable correctness of a narrow mechanism**, at the cost of **completeness as a deployable system**. That's a deliberate choice, not a limitation I ran out of time to fix — a wider, shallower prototype would have let me claim more features while proving less about any single one of them. I'd rather hand over five things that are genuinely tested than fifteen things that are described.
