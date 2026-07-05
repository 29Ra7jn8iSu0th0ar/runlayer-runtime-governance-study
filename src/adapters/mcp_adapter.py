"""
MCP adapter.

This file is intentionally small and is the ONLY file in the prototype that
knows what MCP looks like. Everything in src/gateway.py, src/policy.py, and
src/receipt_log.py is written without any MCP-specific assumptions.

Why this file exists at all, given the gateway is protocol-agnostic: AARM
conformance requires actual interception at a real enforcement point, not
just an abstract capability. MCP is the concrete, testable protocol
available today, and it's what Runlayer's own product intercepts — so this
adapter is the thing that makes the abstract gateway core demonstrably real
rather than theoretical. A second adapter (e.g. for OpenAI function-calling)
could be added here without touching gateway.py, models.py, or
receipt_log.py — that portability is the actual thing being proven.
"""

from __future__ import annotations

from ..models import ActionRequest


def mcp_tool_call_to_action_request(mcp_call: dict, agent_id: str,
                                     session_id: str | None = None,
                                     stated_intent: str | None = None) -> ActionRequest:
    """
    Translates a minimal MCP tool-call shape:

        {"tool": "send_email", "arguments": {"to": "...", "body": "..."}}

    into a protocol-agnostic ActionRequest. Real MCP tool calls carry more
    envelope (server identity, protocol version, request IDs) — this handles
    the subset needed to demonstrate the adapter boundary, not a full MCP
    client implementation. That's a deliberate scope cut, not an oversight.
    """
    if "tool" not in mcp_call:
        raise ValueError("MCP tool call missing required 'tool' field")

    kwargs = {}
    if session_id is not None:
        kwargs["session_id"] = session_id

    return ActionRequest(
        agent_id=agent_id,
        action_name=mcp_call["tool"],
        parameters=mcp_call.get("arguments", {}),
        stated_intent=stated_intent,
        **kwargs,
    )
