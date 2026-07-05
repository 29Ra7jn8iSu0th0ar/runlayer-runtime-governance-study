# Proposed Architecture

**Document Version:** 1.1
**Status:** Engineering Exploration
**Prototype Name:** MCP Audit Gate

---

# Purpose

This document proposes a minimal runtime architecture that explores one engineering question:

> **Why does a production MCP Gateway evolve into a Runtime Governance Layer instead of remaining a simple request proxy — and which piece of that evolution can actually be implemented and tested, rather than just diagrammed?**

The objective is **not** to recreate Runlayer or fully implement the AARM specification. This prototype focuses on a small subset of runtime responsibilities that appear fundamental to production AI systems:

- Runtime interception
- Policy evaluation across all five AARM authorization outcomes
- Tamper-evident execution receipts, hash-chained and independently verifiable

---

# Architecture Goals

**Goal 1** — Every tool invocation must be intercepted before execution, with no path that skips policy evaluation.

**Goal 2** — Every execution decision is evaluated independently from the AI agent — the agent cannot assert its own authorization.

**Goal 3** — Every execution attempt, including denials, produces verifiable evidence.

**Goal 4** — Business logic (what a tool does) stays independent from governance logic (whether the tool call is allowed).

**Goal 5** — The architecture stays intentionally small, so each component has exactly one responsibility and can be reasoned about in isolation.

---

# High-Level Architecture

```
                    +----------------------+
                    |      MCP Client      |
                    +----------+-----------+
                               |
                               |  Tool Request
                               v
                    +----------------------------+
                    |      Protocol Gateway       |
                    |----------------------------|
                    |  Receives Tool Requests     |
                    |  Builds Runtime Context      |
                    |  Coordinates Execution       |
                    +--------------+---------------+
                                   |
                    +--------------+---------------+
                    |                              |
                    v                              v
        +-------------------------+   +---------------------------+
        |      Policy Engine       |   |      Receipt Ledger        |
        |-------------------------|   |---------------------------|
        |  Evaluate Runtime Policy |   |  Generate Receipt          |
        |  Return Decision + Reason|   |  Hash-Chain to Prior Entry |
        |  (5 possible outcomes)   |   |  Expose Chain Verification |
        +------------+-------------+   +--------------+-------------+
                     |                                |
                     +---------------+-----------------+
                                     |
                                     v
                       +-------------------------+
                       |      Mock Tool Layer      |
                       |-------------------------|
                       |  read_file()              |
                       |  send_email()              |
                       |  delete_database()          |
                       +-------------------------+
```

*(Note: this diagram is inline ASCII for now — a cleaner version belongs in
`diagrams/` as a standalone file once the repo is finalized.)*

---

# Component Responsibilities

## 1. Protocol Gateway

Orchestrates execution. Responsibilities:
- Accept incoming tool requests
- Build execution context
- Invoke policy evaluation
- Write the receipt — **before** dispatching execution, not after
- Dispatch approved requests
- Return execution results

The gateway does **not** contain authorization logic itself. Keeping orchestration separate from policy evaluation means governance rules can change without touching the gateway's control flow. This maps to `GatewayCore` in `src/gateway.py`, which has zero knowledge of what any specific policy rule does.

---

## 2. Runtime Context

Before policy can be evaluated, the gateway needs an execution context. This mirrors the actual `ActionRequest` shape in `src/models.py`:

```
{
  "agent_id": "agent-42",
  "action_name": "send_email",
  "parameters": {"to": "external@example.com"},
  "session_id": "a1b2c3...",
  "request_id": "d4e5f6...",
  "timestamp": 1751558400.0,
  "stated_intent": null
}
```

`stated_intent` is present but unused in this prototype — it's a hook for AARM's Extended-tier semantic-drift detection (R7), not something implemented here. See Non-Goals.

---

## 3. Policy Engine

Determines whether execution should proceed. This prototype implements the full set of **five** AARM decisions (R3), not a simplified subset:

| Decision | Meaning |
|---|---|
| `ALLOW` | Request executes immediately, unmodified |
| `DENY` | Execution is rejected |
| `MODIFY` | Execution proceeds, but with parameters altered by policy |
| `STEP_UP` | Execution blocks pending stronger authentication |
| `DEFER` | Execution blocks pending asynchronous human approval |

Policies are intentionally hard-coded predicates, not a rule language. Default behavior when no rule matches is `DENY` — fail-closed, not fail-open. This prototype explores runtime enforcement, not policy authoring.

---

## 4. Receipt Ledger

Every execution attempt — including denials — generates a receipt. Matches the actual `Receipt` dataclass in `src/receipt_log.py`:

```
Receipt {
  request        // the full ActionRequest
  decision        // one of the 5 outcomes above
  policy_id       // which rule produced this decision
  reason          // why — a decision with no reason isn't AARM-conformant reasoning
  prev_hash       // hash of the previous receipt in the chain
  seq             // position in the chain
  entry_hash      // this receipt's own hash, computed over all of the above
}
```

The receipt serves two purposes: it records what decision was made and why, and it creates cryptographic evidence that historical execution records haven't been altered after the fact. The second half of that claim isn't just asserted — `tests/test_receipt_chain.py` corrupts a receipt and verifies detection.

---

## 5. Mock Tool Layer

Three mock tools simulate external systems: `read_file`, `send_email`, `delete_database` (used in tests to exercise ALLOW, STEP_UP, and DENY paths respectively). These are intentionally trivial stubs — their purpose is exercising runtime behavior, not demonstrating application logic.

---

# Execution Flow

```
Receive Tool Request
        ↓
Build Runtime Context
        ↓
Evaluate Policy  (always happens — no fail-open path)
        ↓
Write Receipt  (before execution, including for denials)
        ↓
   Decision:
   ┌─────────┬─────────┬──────────┬───────────┬──────────┐
   │  ALLOW  │ MODIFY  │   DENY   │  STEP_UP  │  DEFER    │
   └────┬────┴────┬────┴────┬─────┴─────┬─────┴────┬─────┘
        │         │         │           │          │
        v         v         v           v          v
    Execute   Execute    Terminal    Block until  Block until
     Tool       Tool                 step-up auth  human approval
        │         │                      │              │
        └────┬────┘                      └──────┬───────┘
             v                                   v
        Return Response              (resolves to Execute or Deny)
```

---

# Separation of Responsibilities

| Responsibility | Component |
|---|---|
| Request coordination | Protocol Gateway |
| Runtime decisions | Policy Engine |
| Execution evidence | Receipt Ledger |
| Business logic | Mock Tool Layer |

Each component owns one responsibility, which is what makes the state machine in `src/models.py` small enough to fit in one table.

---

# Design Decisions

**Decision 1 — Intercept before execution.**
Reason: the runtime gateway is the last point where an action can be evaluated before it affects external systems.

**Decision 2 — Policy evaluation is external to the gateway's own control flow.**
Reason: authorization logic embedded inside orchestration code duplicates governance logic and makes policy evolution harder than it needs to be.

**Decision 3 — Generate a receipt for every execution attempt, including denials.**
Reason: a denied request is operationally valuable evidence. Understanding *why* something was blocked is often as important as understanding what succeeded — a gateway that only logs successes is a highlight reel, not an audit trail.

**Decision 4 — Receipts are hash-chained, not just timestamped.**
Reason: a traditional log is a historical record. A hash chain additionally makes tampering with that record detectable, not just theoretically discouraged.

**Decision 5 — Receipts are written before the executor is called, not after.**
Reason: if execution happened first and logging happened second, a crash in between would leave an action with no record of it at all — exactly the blind spot this whole exercise is about closing.

---

# Prototype Scope

Included:
- Runtime interception before execution
- Policy evaluation across all five AARM decisions
- Receipt generation and independent chain verification
- A protocol-agnostic gateway core with MCP as one pluggable adapter

Not included, intentionally:
- OAuth / enterprise identity providers
- Semantic threat detection or tool-call content analysis
- Prompt injection detection
- Semantic-distance intent-drift detection (AARM R7, Extended tier)
- Distributed execution, multi-region deployment
- Durable persistence (the ledger is in-memory; the hash-chain property doesn't depend on the storage backend)
- Real MCP servers (a minimal adapter is implemented; a full MCP client is not)
- Production-grade policy management or a policy DSL
- OpenTelemetry / structured export (AARM R8)

These are deliberate scope cuts. None of them are required to test the specific hypothesis this prototype is built around.

---

# Relationship to AARM

This prototype is grounded in the public AARM specification (aarm.dev/spec) but does **not** claim conformance — partial or otherwise. It implements the mechanics behind a specific subset of Core requirements:

- **R1** (pre-execution interception, no fail-open) — implemented and tested
- **R3** (intent-aware policy evaluation, five decisions) — implemented and tested
- **R5** (tamper-evident receipts) — implemented, and falsifiably tested
- **R6** (identity binding / non-repudiation) — implemented via `agent_id` baked into every receipt hash

Not attempted: **R2** (context accumulation is stubbed, not real), **R4**, **R7** (semantic drift), **R8** (telemetry export), **R9**. Any omission here is a scope decision made explicit in this document, not something discovered by an outside reader.

---

# Success Criteria

This architecture is successful if the prototype demonstrates that:

- Every tool request is intercepted before execution, with no code path that skips policy evaluation
- Runtime policy reaches all five AARM-defined decisions, not a simplified subset
- Every execution attempt — allowed or denied — produces a receipt
- Tampering with a historical receipt is caught by an automated test, not just claimed in documentation

The objective is not to build an enterprise platform. It's to test a narrower, falsifiable hypothesis:

> **A minimal protocol gateway can force every action through policy evaluation, reach all five AARM authorization outcomes, and produce a receipt chain where tampering is automatically detectable — and that claim either holds under a test written specifically to break it, or it doesn't.**

It holds. `tests/test_receipt_chain.py::test_tampering_with_a_receipt_is_detected` is the test that would fail if it didn't.
