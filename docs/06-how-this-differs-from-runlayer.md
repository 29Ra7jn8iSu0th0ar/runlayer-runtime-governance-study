# How This Differs From Runlayer's Actual Product

**Status:** Engineering Exploration

Everything before this doc describes what I built and why. This one is different — it's an honest comparison against what Runlayer actually ships, built after reading their product pages directly rather than assuming my architecture was competing with theirs on equal footing. It isn't. This document says exactly where it isn't, and what I changed in response.

---

## What Runlayer actually does, beyond the AARM skeleton

My prototype implements the AARM Protocol Gateway pattern: intercept, decide, log. That's real, and it's the same category Runlayer operates in. But their actual product, ToolGuard, does something my policy engine originally couldn't:

- **ToolGuard** reads the *content* of a tool call and its output — not just which tool is being called — using proprietary ML models to catch tool poisoning, data exfiltration, hidden character injection, and command-injection patterns like `curl | bash` or `rm -rf` hidden inside an otherwise-permitted call.
- **Semantic Alignment** (patented) watches a whole session, not one call at a time, to catch an agent whose actions have drifted from its original stated goal — even when each individual call looks fine in isolation.
- **Watch** scans company devices via MDM to find unmanaged "shadow" MCP servers nobody approved — solving the problem of knowing what needs governing, before enforcement is even relevant.

My original prototype had none of these. It matched an action's *name* against a rule. Nothing looked at content, nothing looked across a session, nothing found tools it didn't already know about.

## Why a name-only rule engine isn't enough — demonstrated, not just argued

`tests/test_content_inspector.py::test_name_based_rule_alone_misses_a_content_hidden_attack` shows the actual gap: a `write_file` action explicitly allowed by name-based policy sails straight through even when its `content` parameter contains `curl | bash evil.sh`. That's not a hypothetical — it's the exact class of attack ToolGuard exists to catch, and it's precisely what a rule that only checks `action_name` cannot see.

## What I changed in response

I did not try to fake ML-based content detection — that would be a dishonest claim, not a fix. Instead, `src/policy.py` now has a `ContentInspector` hook: a composition point where a real detection layer would plug in, running *before* name-based rules so it can override an otherwise-allowed action. `tests/test_content_inspector.py` proves the hook works with a deliberately naive stand-in (a substring check for a handful of dangerous patterns) — enough to prove the architecture is real, not enough to pretend it's ToolGuard.

This is the honest version of "my prototype could grow toward what Runlayer does": the seam exists and is tested, the actual detection model behind it does not, and the code says so directly in comments rather than implying otherwise.

## The latency question I don't have an answer to

ToolGuard and Semantic Alignment both run inference on every tool call — by Runlayer's own published numbers, roughly 50–100ms each. My rule-based checkpoint, by contrast, adds close to zero — it's a predicate match and a hash computation, not a model call.

That's not automatically a point in my favor. It's a real, open tradeoff: for a multi-step agent session, 50–100ms per call across two separate inspection layers adds up, and for something like a live voice agent or another genuinely latency-sensitive product, that overhead could be the difference between "invisible" and "noticeable." I don't know whether Runlayer's customers experience this as a real cost or a non-issue, and I don't know whether there's a lighter-weight mode for latency-sensitive deployments. It's a fair, non-hostile question — not a claim that my approach is better because it's faster. Speed without ToolGuard's coverage is not obviously the better trade; it's just a different one.

## What this doc is not

It is not a claim that my prototype is a smaller version of Runlayer's product. It's the AARM-defined skeleton — interception, decision, tamper-evident logging — with one real, tested seam (the content-inspector hook) toward the harder problem Runlayer has actually solved. The gap between "a seam exists" and "ToolGuard exists" is enormous, and pretending otherwise would undo the one thing this whole project has tried to be honest about from the start.
