# My Analysis

**Status:** Engineering Exploration

**Objective:** Explain my understanding of why a production MCP gateway evolves into a runtime governance layer, and what that suggests about the architectural bets underneath a company like Runlayer.

---

## My Initial Assumption

Before reading Runlayer's engineering posts and the AARM specification, I assumed an MCP gateway was primarily responsible for forwarding requests between AI agents and external tools. In that mental model, the gateway behaves like a traditional API gateway:

```
Agent -> Gateway -> Tool
```

The gateway receives a request, forwards it to the target tool, and returns the response. For experimentation and small projects, this is often sufficient. After actually studying the problem space, I think this assumption breaks down fast once you're in production.

---

## The Problem Is Not Connectivity

At first it looks like the challenge is enabling communication between agents and tools. After reading the AARM spec and Runlayer's recent posts, I think connectivity is only the first layer. The harder problem starts *after* connectivity already exists. Once an agent can invoke tools, the system has to answer runtime questions before execution happens — who's requesting this, which agent is acting on whose behalf, should this specific action be allowed, does it need extra approval, how do you reconstruct it later if something goes wrong. These are governance questions, not networking questions — and once I started reading the AARM spec instead of just Runlayer's marketing language, I noticed those five questions map almost one-to-one onto specific numbered requirements (R1 pre-execution interception, R3 the actual decision, R5 the receipt, R6 the identity binding). That was the point where this stopped feeling like a Runlayer-specific idea and started feeling like an actual category with a shared vocabulary.

---

## The Shift From Transport To Runtime Decisions

The most useful reframe I found was that enterprise AI changes what the gateway is *for*. A traditional gateway transports requests. A runtime gateway decides whether requests should execute. Instead of:

```
Receive Request -> Forward Request
```

I now think about it as:

```
Receive Request -> Build Runtime Context -> Evaluate Policy -> Produce Decision -> Generate Receipt -> Execute Tool
```

The gateway stops being a passive pipe and becomes an active decision point. Worth noting: the receipt gets generated *before* execution in that ordering, not after — that's not an accident of the diagram, it's the answer to a question I kept running into (what happens if the process crashes between deciding and doing?).

---

## Why Runtime Becomes The Trust Boundary

One thing that kept coming up in my research: AI agents don't behave like deterministic software. The same agent can produce different tool calls depending on context, prompt history, or memory state. That means trusting the agent's output isn't enough — trust has to shift to the runtime layer that evaluates every requested action before it executes. It's a real change in where the trust boundary sits: not "do I trust what the agent decided to do," but "do I trust the layer that checked whether it was allowed to."

---

## Why Auditability Matters

The idea that resonated most: execution history has to be part of the system itself, not an operational afterthought bolted on later. If an agent does something unexpected, understanding what happened needs more than a normal application log — it needs the requested action, the decision made, the runtime context, and the exact order things happened in, in a form you can trust wasn't edited after the fact. That last part is what pushed me toward a hash-chained receipt rather than a plain log table for the prototype — a log you can edit after an incident isn't evidence, it's a suggestion.

---

## What I Think Runlayer Is Betting On

This part isn't stated anywhere in their material directly — it's my own read, pieced together from what's consistent across their blog posts, product pages, and the roles they're hiring for. I could be wrong about any of these, and I'd genuinely want to be corrected if so.

**Bet 1 — AI agents become a default way of interacting with enterprise systems, not a novelty layer on top of existing software.** If this isn't true, the whole category doesn't need to exist. Everything else follows from this being true.

**Bet 2 — Organizations stay multi-model.** Their positioning as protocol-agnostic infrastructure (rather than a feature bundled into one vendor's platform) only makes sense if enterprises keep running Claude, GPT, and open-source models side by side. If the market consolidated to one dominant provider, governance could live inside that provider instead of as a separate layer.

**Bet 3 — Governance has to be centralized, not distributed per-agent.** This is the same shift described above (runtime interception over per-agent authorization logic) applied at the company level. It's why a gateway is the product, not a library you import into each agent.

**Bet 4 — Policies change faster than the agents or applications they govern.** If policy logic lived inside each agent's code, every policy change would mean redeploying agents. Keeping policy evaluation external only makes sense if you expect policy to be the thing that moves quickly.

**Bet 5 — The runtime, not the prompt or the model weights, is where the actual trust boundary sits.** This is the assumption I find most interesting, because it implies something about their own durability: if MCP eventually gets much stronger native security, or gets replaced by a different protocol entirely, a company betting on "runtime is the trust boundary" survives that change. A company that had bet on "MCP-specific patching" wouldn't.

---

## My Own Engineering Assumptions

These guided the prototype specifically — separate from what I think Runlayer as a company is betting on above. These are my interpretations of public material, not verified claims about anyone's internal architecture.

**Assumption 1** — Enterprise AI systems will increasingly rely on autonomous tool execution rather than isolated chat interactions.
Confidence: High. This is close to a precondition for the whole problem existing at all.

**Assumption 2** — Policies governing tool access evolve independently of the agents themselves, so policy evaluation should stay external to agent implementations.
Confidence: Medium. Reasonable given Bet 4 above, but I haven't seen it stated as an explicit design principle anywhere.

**Assumption 3** — Runtime interception is a more consistent enforcement point than authorization logic embedded inside individual agents.
Confidence: Medium. This is the assumption the prototype's architecture depends on most directly — it's the reason `GatewayCore` never trusts anything the agent claims about itself.

**Assumption 4** — Organizations need verifiable execution history, not conventional application logs, when investigating autonomous behavior.
Confidence: High. This is the one AARM states explicitly (R5) rather than something I'm inferring.

---

## Non-Goals

This prototype intentionally does not attempt several genuinely important problems. Leaving them out isn't an oversight — it's what let me actually finish something small enough to be honest about:

- Semantic threat detection
- Prompt injection prevention
- Enterprise identity providers / OAuth brokers
- Distributed runtime deployment
- Production-grade policy engines or a policy language
- Model-specific protections
- Semantic-distance intent-drift detection (AARM's Extended tier, R7) — I left a `stated_intent` field on the request object as a hook for this, but didn't implement the actual drift logic

These are all valuable problems. They're just not necessary for answering the specific question I set out to answer.

---

## My Hypothesis

> A minimal protocol gateway can be built to force every action through policy evaluation before execution, reach all five AARM authorization outcomes, and produce a receipt chain where tampering is automatically detectable — not just described as a property, but caught by a test written to try to break it.

I deliberately narrowed this from my first draft, which claimed something closer to "gateways evolve into governance layers because forwarding alone can't provide enough accountability." That version sounded right, but I couldn't think of a way a small prototype could actually prove or disprove it — it's more of a thesis than a hypothesis. What I landed on instead is smaller, but it's something the code either does or doesn't do.

---

## Questions I Still Have

- Should runtime policy evaluation fail open or fail closed when the gateway itself is unavailable? I defaulted to fail-closed in the prototype, but I'm not fully confident that's right under real availability pressure.
- How should policy changes affect a long-running agent workflow that started under the old policy?
- How should nested agent identities be represented across multiple tool invocations — an agent calling a tool that itself invokes another agent?
- What's the right lifecycle for an execution receipt — does it ever expire, get archived, get subpoenaed?
- At what point should human approval actually interrupt an autonomous workflow, versus queue asynchronously without blocking it?

I'm leaving these open rather than guessing at answers. Answering them for real would need production constraints and operational experience I don't have yet — which is exactly the kind of thing I'd want to learn by actually working on this problem rather than speculating about it from outside.
