# Open Questions

**Status:** Engineering Exploration

This is the last document in the sequence on purpose. Everything before this stated a hypothesis, an architecture, and a set of tradeoffs with some confidence. This file is the opposite — it's what I don't know, organized by how answerable it actually is, rather than smoothed over to make the rest of the document look more finished than it is.

---

## Questions about the architecture that I genuinely can't resolve alone

**How should a `DEFER`red or `STEP_UP`'d action actually resume?**
The state machine in `src/models.py` defines `AWAITING_APPROVAL -> EXECUTED` and `AWAITING_STEP_UP -> EXECUTED` as legal transitions, but nothing in this prototype implements what triggers them. Does a human approval come back as a new `ActionRequest` referencing the original `request_id`, or does the original request get resumed in place? Those are different systems with different failure modes, and I don't have enough production experience with either to know which is right.

**Does hash-chain correctness survive concurrent writers?**
The chain in `src/receipt_log.py` assumes a single writer appending sequentially. At real request volume, multiple actions from different agents would need to write receipts concurrently. Does that require sharding the chain (per session? per agent?), a different structure entirely (a Merkle tree instead of a linear chain), or accepting a single coordinating writer as an intentional bottleneck? I don't know which of these is right, or whether the answer changes the correctness argument for tamper-evidence.

**Immutable audit trail vs. the right to be forgotten — do these actually conflict?**
This one occurred to me late, and I don't think either source document I started from raised it. A hash-chained receipt's integrity guarantee depends on hashing the exact original content — including request parameters, which could contain PII (an email address in a `send_email` call, a customer ID in a `query_database` call). If a data-retention policy later requires deleting that PII, doing so breaks the hash chain from that point forward, because the recomputed hash of the redacted entry won't match the stored one. I don't know whether the real answer is "redact only in a display layer, never the underlying receipt," "accept that PII in receipts needs its own separate retention policy," or something structural I haven't thought of.

**What does `ExecutionState.FAILED` actually mean, and when does the system transition into it?** — **Resolved.** `GatewayCore.handle()` now catches an executor exception, transitions `EXECUTED -> FAILED`, and appends a second receipt (`policy_id="execution-failed"`) chained onto the same tamper-evident ledger as the original decision. See `tests/test_execution_failure.py`.
Flagged in `04-tradeoffs.md` — this state exists in the model but nothing in the current prototype transitions into it. A tool call that raises an exception after being ALLOWed currently has no distinct representation from one that succeeded. This is closer to an acknowledged implementation gap than an open design question, but I'm listing it here because I haven't decided the right fix: does a failed execution get its own receipt referencing the original one, or does the original receipt get amended (which would touch the tamper-evidence question above again)?

*(Resolved after writing the above: a failed execution gets its own receipt, chained onto the original — not an amendment to it, since amending an already-hashed receipt would have broken the exact tamper-evidence property this project is built around. Left the original paragraph above as written, since it's the actual reasoning that led to the fix, not a mistake to hide.)*

---

## Questions I could only really answer with real production experience

**Should policy evaluation fail open or fail closed when the policy engine itself is unavailable?**
I defaulted to fail-closed for unmatched actions (see `04-tradeoffs.md`, item 2), which I think is right as a default. But I'm not confident it's right under real availability pressure — a policy engine outage that blocks all agent activity across an organization is a real operational cost that "fail-closed is more secure" doesn't fully answer by itself.

**How should policy changes affect a workflow that's already in flight?**
If policy changes mid-session, does an agent's already-approved multi-step workflow get re-evaluated against the new policy, or does it finish under the policy that was active when it started? Both have obvious failure modes (a revoked permission not taking effect immediately, vs. a legitimate long-running workflow getting killed mid-way by an unrelated policy update).

**How should nested or delegated agent identity be represented?**
`ActionRequest.agent_id` assumes one flat identity per action. Real systems will likely have agents that invoke other agents, or agents acting through a human's delegated authority. Whether that needs a chain-of-custody field, a separate "acting_on_behalf_of" concept, or something else isn't something I could reason my way to without seeing how it actually breaks in practice.

**At what point should human approval interrupt an autonomous workflow, versus queue without blocking it?**
`DEFER` in this prototype blocks synchronously. A real system probably needs both a blocking and non-blocking version of human-in-the-loop, and I don't have a strong intuition for where the line should sit.

---

## The one question that's specifically about Runlayer, not about the architecture

**Does Runlayer's "AARM Extended Conformance" claim reflect the AARM Working Group's independent conformance review process, or is it closer to a self-declared "Aligned" claim using Conformant-tier language?**
Vanta's own AARM donation announcement explicitly distinguishes "Aligned" (self-declared) from "Conformant" (independently reviewed) as two different tiers. I genuinely don't know which one applies to Runlayer's public claim, and I'd rather ask directly than assume either way. This is the one question in this document that isn't about my own prototype's limitations — it's a real curiosity about how the standard is actually being applied in practice, from someone who just spent real time reading the spec it's based on.

---

## Why this document ends the sequence

I don't expect this prototype to represent the right architecture for a production system — I expect it to represent one careful, falsifiable pass at a small slice of a much larger problem, done honestly enough that a wrong assumption anywhere in it would be worth someone telling me about. If any of the reasoning across these five documents is off, I'd genuinely like to know where.
