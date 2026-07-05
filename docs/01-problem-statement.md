# Problem Statement

## Why Does an MCP Gateway Become a Runtime Governance Layer?

> This document is an engineering exploration inspired by Runlayer's recent
> writing on enterprise AI infrastructure and the public Autonomous Action
> Runtime Management specification (AARM, CSA Technical Working Group,
> aarm.dev/spec).
>
> The goal is not to reproduce Runlayer's product or implement the complete
> AARM specification. It is to understand, and then partially test, one
> specific engineering question:
>
> **Why does a production MCP gateway evolve beyond request forwarding into
> a runtime governance layer — and which piece of that evolution can
> actually be proven correct in a small prototype, rather than just argued
> for in prose?**

---

## Background

The Model Context Protocol (MCP) provides a standardized way for AI agents
to discover and invoke external tools. At first glance, building an MCP
gateway looks like plain request forwarding:

```
Agent -> MCP Gateway -> Tool
```

For experimentation, that's sufficient. Production enterprise systems
introduce a different class of requirement: the gateway has to keep
autonomous systems observable, governable, and accountable while they touch
business-critical tools and data. As agents gain the ability to act on a
user's behalf, the gateway becomes the natural enforcement point for runtime
decisions, and the governing question shifts from:

> "Can the agent call the tool?"

to

> "Should this specific action be allowed to execute under the current
> runtime context — and can that decision be proven correct after the fact?"

---

## Why Request Forwarding Is No Longer Enough

Forwarding is a networking concern. Enterprise AI adoption introduces
governance concerns that map directly onto specific AARM requirements,
not generic best practice:

| Question a production runtime must answer | AARM requirement |
|---|---|
| Which identity is requesting this action, and can that binding survive scrutiny later? | R6 — identity binding, non-repudiation |
| Is the requested action evaluated against policy *before* it executes, with no fail-open path? | R1 — pre-execution interception |
| Does this specific action warrant allow, deny, modification, step-up auth, or deferred human approval? | R3 — intent-aware policy evaluation, five decisions |
| Can the execution be reconstructed later for investigation? | R5 — tamper-evident receipts |
| Can the organization prove runtime decisions were not altered after the fact? | R5 — tamper-evidence, specifically |

A transparent proxy answers none of these. The gateway has to become
responsible for evaluating runtime context before execution occurs, not
just relaying bytes.

---

## Engineering Problem — What This Prototype Actually Investigates

Implementing an entire security platform isn't the goal. This prototype
investigates a deliberately smaller, falsifiable question:

> **Can a minimal protocol gateway (a) force every action through policy
> evaluation before execution with no fail-open path, (b) reach all five
> AARM authorization outcomes, and (c) produce an execution receipt chain
> where post-hoc tampering is *detectable by an automated test*, not just
> asserted as a property in documentation?**

This is narrower than "gateways evolve into governance layers" — and
deliberately so. That broader claim is closer to a thesis than something a
weekend prototype can prove. What a small, honest prototype *can* prove is
whether the specific mechanisms AARM requires (interception ordering,
five-way decisions, tamper-evident receipts) are implementable as a
deterministic, testable system rather than a hand-wavy diagram. The
`tests/test_receipt_chain.py::test_tampering_with_a_receipt_is_detected`
test is the actual proof point for (c) — it corrupts a receipt after the
fact and asserts the chain verification catches exactly where.

---

## Scope

Included:
- Tool-call interception before execution (R1)
- Runtime policy evaluation reaching all five AARM decisions (R3)
- Tamper-evident execution receipts, hash-chained (R5)
- Identity binding on every receipt (R6)
- Receipt-chain verification, independently testable

Not included, intentionally:
- Threat detection or anomaly scoring on tool-call content
- Prompt injection detection
- Enterprise identity provider / OAuth integration
- Distributed deployment, multi-region execution
- A policy language or DSL — rules are plain predicates on purpose
- Semantic-distance intent-drift detection (R7, Extended tier) — the
  `stated_intent` field exists on `ActionRequest` so a real implementation
  has somewhere to hang this, but no drift logic is implemented here
- A complete implementation of the AARM specification

These omissions are deliberate scope cuts, not gaps I didn't notice. The
objective is to understand and partially validate the runtime gateway's
core responsibilities, not to reproduce a production platform.

---

## What Would Make This Hypothesis Wrong

Worth stating explicitly, since a falsifiable hypothesis needs a real way to
fail: if the tampering test *didn't* reliably catch corruption — if an
attacker could edit a receipt's decision or parameters without breaking
`verify_chain()` — the tamper-evidence half of this hypothesis would be
false, regardless of how clean the state machine looks. That's the actual
bar the prototype is held to, not "does this look like reasonable
architecture."
