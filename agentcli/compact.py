"""Conversation summarization for context window management.

Uses a fast model call to summarize the conversation, preserving:
- What the user asked for
- What was accomplished (including tool results)
- Key files read/modified
- Important decisions and context
"""

COMPACT_PROMPT = """\
Summarize the following conversation between a user and an AI coding assistant. \
Your summary will replace the conversation history, so it must preserve all important context.

Include:
1. What the user asked for (all tasks/requests)
2. What was accomplished (files created, modified, commands run)
3. Key technical decisions made
4. Current state (what's done, what's in progress, what's pending)
5. Any errors encountered and how they were resolved
6. Important file paths and code patterns discussed

Be concise but complete — another AI will continue the conversation using only your summary.

Conversation:
"""


def summarize_conversation(client, messages: list[dict],
                           model: str, cwd: str | None = None) -> list[dict]:
    """Summarize the conversation history to reduce context size.

    Returns a new messages list with a single summary user message.
    """
    # Build a text representation of the conversation
    conv_parts = []
    for msg in messages:
        role = msg["role"]
        content = msg.get("content", "")

        if isinstance(content, str):
            conv_parts.append(f"[{role}]: {content}")
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    btype = block.get("type", "")
                    if btype == "text":
                        conv_parts.append(f"[{role}]: {block['text']}")
                    elif btype == "tool_use":
                        name = block.get("name", "?")
                        inp = block.get("input", {})
                        # Summarize tool input
                        inp_summary = _summarize_dict(inp, max_len=200)
                        conv_parts.append(f"[tool_call: {name}] {inp_summary}")
                    elif btype == "tool_result":
                        result_text = block.get("content", "")
                        if isinstance(result_text, str):
                            # Truncate long results
                            if len(result_text) > 500:
                                result_text = result_text[:250] + "..." + result_text[-250:]
                            conv_parts.append(f"[tool_result]: {result_text}")
                    elif btype == "thinking":
                        # Skip thinking blocks in summary
                        pass
                elif hasattr(block, "text"):
                    conv_parts.append(f"[{role}]: {block.text}")

    conversation = "\n".join(conv_parts)

    # Truncate if the conversation itself is too long for the summary call
    if len(conversation) > 100_000:
        # Keep first and last parts
        conversation = conversation[:50_000] + "\n\n...(middle truncated)...\n\n" + conversation[-50_000:]

    # Detect client type: OpenAI-compatible (vLLM) vs Anthropic
    is_openai_client = hasattr(client, "chat")

    if is_openai_client:
        # Local vLLM backend — use same model, no downgrade needed
        response = client.chat.completions.create(
            model=model,
            max_tokens=4096,
            messages=[{
                "role": "user",
                "content": COMPACT_PROMPT + conversation,
            }],
        )
        summary_text = response.choices[0].message.content or ""
    else:
        # Anthropic backend — use a fast model for summarization
        summary_model = model
        if "opus" in model:
            summary_model = model.replace("opus", "sonnet")
        response = client.messages.create(
            model=summary_model,
            max_tokens=4096,
            messages=[{
                "role": "user",
                "content": COMPACT_PROMPT + conversation,
            }],
        )
        summary_text = response.content[0].text

    # Identity re-injection: after compression the model needs to be re-grounded
    # in its role and working directory so long-session drift doesn't occur.
    cwd_line = f"\nCurrent working directory: {cwd}" if cwd else ""
    identity_header = (
        f"[You are Agent CLI, an AI coding assistant.{cwd_line}]\n"
        "[The conversation was compacted to save context. "
        "Summary of the previous session:]\n\n"
    )

    return [{
        "role": "user",
        "content": (
            f"{identity_header}"
            f"{summary_text}\n\n"
            "[Continue from where we left off. The user's next message follows.]"
        ),
    }]


def _summarize_dict(d: dict, max_len: int = 200) -> str:
    """Summarize a dict for display, truncating values."""
    parts = []
    for k, v in d.items():
        v_str = str(v)
        if len(v_str) > 80:
            v_str = v_str[:77] + "..."
        parts.append(f"{k}={v_str}")
    result = ", ".join(parts)
    if len(result) > max_len:
        result = result[:max_len - 3] + "..."
    return result


def estimate_tokens(messages: list[dict]) -> int:
    """Rough estimate of token count (4 chars ~ 1 token).

    This is a fallback — prefer using actual API-reported token counts
    from the Agent.last_input_tokens field.
    """
    total_chars = 0
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, str):
            total_chars += len(content)
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    for key in ("content", "text", "thinking"):
                        val = block.get(key, "")
                        if isinstance(val, str):
                            total_chars += len(val)
                elif hasattr(block, "text"):
                    total_chars += len(block.text)
    return total_chars // 4
