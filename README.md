# Runtime Governance for AI Agents: A Design Exploration

After reading Runlayer's public engineering material and the AARM
specification (aarm.dev/spec) it aligns with, I wanted to understand the
infrastructure problem behind enterprise AI adoption deeply enough to
implement a small, honest slice of it. This is that exploration — not a
redesign of Runlayer, and not a claim to have solved anything they haven't.

**The question I actually tried to answer:** if I joined a runtime-governance
team next Monday, how would I reason about one small piece of the problem —
and can I prove that reasoning with code that fails when it should fail?

## Where things live

- `docs/01-problem-statement.md` — why this problem exists, and the
  falsifiable version of the hypothesis
- `docs/02-my-analysis.md` — what I think Runlayer's architecture is betting
  on, and my own assumptions going in
- `docs/03-proposed-architecture.md` — the full architecture, all 5 AARM
  decisions, component-by-component
- `docs/04-tradeoffs.md` — 7 honest tradeoffs, including one gap found and
  closed while writing this document
- `docs/05-open-questions.md` — what's still unresolved, including one
  question specifically about Runlayer's own AARM conformance claim
- `docs/06-how-this-differs-from-runlayer.md` — a direct comparison against
  Runlayer's actual product (ToolGuard, Semantic Alignment, Watch), what
  a name-only rule engine misses that they catch, and the one architectural
  change made in response
- `diagrams/` — before/after architecture diagrams and a comparison diagram
  against Runlayer's actual approach, as real SVG/PNG files

## Hypothesis

> Runtime policy enforcement is easier to reason about — and easier to
> audit after the fact — when execution is modeled as a deterministic state
> machine with a closed set of legal transitions, and every decision is
> written to a tamper-evident, hash-chained receipt log before any
> downstream action is taken.

Everything in `src/` exists to test that hypothesis. Nothing in `src/` exists
to be a product.

## Why this problem exists (Company Thesis)

The bottleneck in enterprise AI adoption isn't model capability. It's trust:
better models produce more capable agents, which make more powerful and more
autonomous tool calls, which creates enterprise risk that authentication
alone doesn't address (auth answers "is this agent who it claims to be,"
not "should this specific action, right now, be allowed"). That gap is why
runtime — not build-time, not prompt-time — is the trust boundary that
matters, and why a control plane sitting between agent and tool, evaluating
every action before it executes, is a structurally different thing from a
smarter model or a better system prompt.

## The specific slice explored here (Problem Thesis)

Not threat detection. Not prompt injection prevention. Just: **given an
action request from an agent, can a gateway (a) force policy evaluation
before execution with no fail-open path, (b) reach all five AARM
authorization outcomes (allow / deny / modify / step-up / defer), and
(c) produce a receipt trail where tampering is detectable, not just
theoretically prevented?**

Grounded explicitly in the open AARM spec (Autonomous Action Runtime
Management, CSA Technical Working Group, aarm.dev/spec) rather than an
invented architecture:

| AARM Requirement | What this prototype does about it |
|---|---|
| R1 — Pre-execution interception, no fail-open | `GatewayCore.handle()` always evaluates policy before any executor call; unmatched actions default-deny (see `tests/test_gateway_flow.py::test_unmatched_action_fails_closed_by_default`) |
| R2 — Context accumulation | Stubbed at the `CONTEXT_ACCUMULATED` state — see Non-Goals |
| R3 — Intent-aware policy evaluation, 5 decisions | `src/policy.py`, all 5 `Decision` values reachable — see `tests/test_state_machine.py::test_policy_evaluated_can_reach_all_four_outcomes` |
| R5 — Tamper-evident receipts | `src/receipt_log.py`, hash chain; falsifiable in `tests/test_receipt_chain.py` |
| R6 — Identity binding, non-repudiation | Every `ActionRequest.agent_id` is baked into the receipt's hash — mutating it breaks the chain |
| R7 (Extended) — Semantic distance / intent drift | `ActionRequest.stated_intent` exists as a field but is not yet used for drift detection — see Non-Goals |

## Before / After

**Before — a plain gateway has no checkpoint:**

![Before: plain gateway, no checkpoint](diagrams/before-no-checkpoint.png)

**After — with a protocol-agnostic checkpoint added:**

![After: gateway core with a checkpoint](diagrams/after-with-checkpoint.png)

**What Runlayer's actual product adds beyond a name-based checkpoint** (see
`docs/06-how-this-differs-from-runlayer.md` for the full comparison):

![Runlayer's actual approach: ToolGuard and Semantic Alignment](diagrams/runlayer-actual-approach.png)

## Architecture

Protocol-agnostic core, MCP as one pluggable adapter — not "built around
MCP." AARM's own spec requires conformance "regardless of the underlying
model, framework, or environment," and Runlayer's own public description of
intercepting tool calls between AI clients and MCP servers matches AARM's
**Protocol Gateway** reference architecture specifically (one of four AARM
defines; the others are SDK/Instrumentation, Kernel/eBPF, and Vendor
Integration). This prototype implements a Protocol Gateway core generically,
with MCP as the concrete, testable front door:

```
ActionRequest (protocol-agnostic)
        ^
        |  translated by
src/adapters/mcp_adapter.py   <- the only file that knows what MCP looks like
        |
        v
src/gateway.py (GatewayCore)  <- never imports from adapters/
        |
   RECEIVED -> CONTEXT_ACCUMULATED -> POLICY_EVALUATED -> {EXECUTED | DENIED | AWAITING_STEP_UP | AWAITING_APPROVAL}
        |
        v
src/receipt_log.py (ReceiptLedger)  <- hash-chained, written before execution
```

A second adapter (OpenAI function-calling, a custom agent framework) could be
added under `src/adapters/` without touching `gateway.py`, `models.py`, or
`receipt_log.py`. That portability is the thing actually being tested — not
asserted in prose, but structurally true because the gateway core has zero
imports from the adapters package. `grep -r "adapters" src/gateway.py
src/models.py src/receipt_log.py src/policy.py` returns nothing.

Every non-obvious decision explains *why*, not just *what*:
- **Hash chain, not a database with ACLs** — persistence isn't the property
  under test here; tamper-evidence is. A chain makes that property
  inspectable in ~100 lines independent of storage backend.
- **Fail-closed default in the policy engine** — directly answers "should
  policy evaluation fail open or fail closed" with a tested default rather
  than leaving it as an open question.
- **Receipt written before executor is called** — a crash between execution
  and logging would leave an action with no record. Writing the receipt
  first closes that window.

## Non-Goals (explicitly out of scope)

- Real threat detection / ML-based content analysis — `src/policy.py` now
  has a `ContentInspector` hook (the composition point a real model would
  plug into, proven with a toy stand-in in `tests/test_content_inspector.py`),
  but no actual detection model. See `docs/06-how-this-differs-from-runlayer.md`
  for exactly why this line moved from "not attempted" to "seam exists, model doesn't."
- Prompt injection prevention
- Real OAuth / enterprise IdP integration
- A policy language or DSL (rules are plain Python predicates on purpose —
  policy expressiveness is a different hypothesis than the one under test)
- Distributed deployment, multi-region, or any persistence beyond in-memory
- Real execution against live tools (the executor is a stub)
- R7's semantic-distance intent-drift detection — the `stated_intent` field
  exists so a real implementation has somewhere to hang this, but no drift
  logic is implemented
- Shadow MCP / tool discovery (what Runlayer's Watch product does) — this
  prototype assumes it already knows what it's governing

## Two gaps that were found and closed, not just documented

- **`ExecutionState.FAILED` was structurally unreachable.** Flagged in
  `docs/04-tradeoffs.md` and `docs/05-open-questions.md` as an acknowledged
  gap. Fixed: `GatewayCore.handle()` now catches an executor exception,
  transitions `EXECUTED -> FAILED`, and appends a second tamper-evident
  receipt describing the failure — chained onto the same ledger as the
  original decision, not an amendment to it. See
  `tests/test_execution_failure.py`.
- **Name-based rules can't see attack payloads hidden in parameters.**
  Found while comparing this prototype directly against Runlayer's actual
  ToolGuard product (`docs/06-how-this-differs-from-runlayer.md`). Fixed
  architecturally, not by faking ML detection: `src/policy.py` now runs
  pluggable `ContentInspector`s before name-based rules, proven with a toy
  inspector in `tests/test_content_inspector.py` that catches a payload a
  name-only rule would have allowed.

## Open questions I don't have answers to

- Does Runlayer's own "AARM Extended Conformance" claim reflect the AARM
  Working Group's independent conformance review process, or is it a
  self-declared "Aligned" claim using Conformant-tier language? (Vanta's own
  donation announcement distinguishes the two explicitly — worth asking
  directly rather than assuming either way.)
- How should a `DEFER`red action's eventual human approval re-enter this
  state machine cleanly — as a new `ActionRequest`, or as a resumed one? I
  left `AWAITING_APPROVAL -> EXECUTED` as a legal transition but didn't
  implement what triggers it.
- At what request volume does a single-writer hash chain become a
  contention bottleneck, and does that argue for sharding by session_id?

## What I'd genuinely want corrected

I don't expect this to represent the right architecture — I expect it to
represent one careful pass at a small, real slice of the problem, done
honestly enough that a wrong assumption here would be worth someone telling
me about. If any of the AARM-requirement mapping above is off, I'd
genuinely like to know.

## Running it

```
pip install pytest --break-system-packages
python -m pytest tests/ -v
```

17 tests, all passing. Three worth knowing about specifically:
- `tests/test_receipt_chain.py::test_tampering_with_a_receipt_is_detected` —
  corrupts a receipt after the fact and asserts the chain verification
  catches exactly where.
- `tests/test_execution_failure.py::test_execution_failure_is_recorded_as_a_second_tamper_evident_receipt` —
  proves a tool call that fails after being ALLOWed is recorded, not
  silently dropped.
- `tests/test_content_inspector.py::test_content_inspector_catches_what_name_based_rules_miss` —
  proves the content-inspector hook actually catches a payload a name-only
  rule would have missed.
