"""OpenAI-compatible API helpers for local vLLM backends.

Converts between the Anthropic message format used internally and the
OpenAI message/tool format expected by vLLM's /v1/chat/completions endpoint.

The codebase stores all conversation history in Anthropic format.
These functions translate on the fly before each API call.
"""

from __future__ import annotations
import json


def to_openai_messages(messages: list[dict]) -> list[dict]:
    """Convert an Anthropic message list to OpenAI chat format.

    Key differences handled:
    - Anthropic batches multiple tool_results in one role:user message;
      OpenAI requires each tool result as a separate role:tool message.
    - Anthropic tool_use blocks become OpenAI tool_calls on the assistant message.
    - Anthropic thinking blocks are dropped (no OpenAI equivalent).
    """
    result: list[dict] = []

    for msg in messages:
        role = msg["role"]
        content = msg.get("content", "")

        # Plain string content (simple user messages after compaction)
        if isinstance(content, str):
            if content:
                result.append({"role": role, "content": content})
            continue

        if not isinstance(content, list):
            continue

        text_blocks      = [b for b in content if isinstance(b, dict) and b.get("type") == "text"]
        tool_use_blocks  = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
        tool_result_blocks = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]

        if tool_result_blocks:
            # Each tool result becomes its own role:tool message
            for tr in tool_result_blocks:
                content_val = tr.get("content", "")
                if isinstance(content_val, list):
                    content_val = "\n".join(
                        b.get("text", "") for b in content_val
                        if isinstance(b, dict) and b.get("type") == "text"
                    )
                result.append({
                    "role": "tool",
                    "tool_call_id": tr["tool_use_id"],
                    "content": str(content_val),
                })
        else:
            # User message or assistant message with text / tool calls
            text_content = "\n".join(b["text"] for b in text_blocks) if text_blocks else None
            openai_msg: dict = {"role": role, "content": text_content}

            if tool_use_blocks:
                openai_msg["tool_calls"] = [
                    {
                        "id": tu["id"],
                        "type": "function",
                        "function": {
                            "name": tu["name"],
                            "arguments": json.dumps(tu["input"]),
                        },
                    }
                    for tu in tool_use_blocks
                ]

            if openai_msg.get("content") is not None or openai_msg.get("tool_calls"):
                result.append(openai_msg)

    return result


def to_openai_tools(tools: list[dict]) -> list[dict]:
    """Convert Anthropic tool definitions to OpenAI function format."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t["input_schema"],
            },
        }
        for t in tools
    ]
