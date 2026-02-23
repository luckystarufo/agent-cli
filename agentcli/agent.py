"""Streaming agent loop - yields AgentEvent objects.

Key features:
- Generator-based streaming: run_turn() yields events, caller renders
- Prompt caching via cache_control on system prompt blocks
- Files-read tracking with read-before-edit enforcement
- Graceful Ctrl+C mid-stream interruption
- Context window intelligence with auto-compact
- Proper handling of thinking, text, and tool_use blocks
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Generator, Any

import anthropic

from agentcli.config import Config
from agentcli.cost import CostTracker
from agentcli.system_prompt import build_system_prompt, build_system_prompt_string
from agentcli.memory import load_agent_md
from agentcli.openai_compat import to_openai_messages, to_openai_tools
from agentcli.compact import summarize_conversation
from agentcli.permissions import check_permission
from agentcli.tools import TOOLS, TOOL_HANDLERS
from agentcli.tools.base import ToolResult
from agentcli.tools.bash_tool import set_cwd, drain_background_tasks
from agentcli.tools.task_manager import init_task_manager
from agentcli.tools.task_agent import set_agent_config
from agentcli.tools.skill_tool import set_skills_cwd


# Context window limits
MAX_CONTEXT_TOKENS = 200_000
COMPACT_WARNING_THRESHOLD = 0.80  # warn at 80%
COMPACT_AUTO_THRESHOLD = 0.90     # auto-compact at 90%


@dataclass
class AgentEvent:
    """Event yielded by the agent loop."""
    type: str
    # Types: text_start, text_delta, text_stop,
    #        thinking_start, thinking_delta, thinking_stop,
    #        tool_call, tool_result, tool_denied,
    #        usage, warning, error, interrupted, done
    data: Any = None


class InterruptedError(Exception):
    """Raised when the user interrupts streaming with Ctrl+C."""
    pass


def _extract_tool_calls_from_text(text: str, known_tools: set) -> tuple[str, list[dict]]:
    """Fallback: extract tool-call JSON blobs that a model emitted as plain text.

    Some local models don't properly use the structured tool-calling API and
    instead emit tool calls as text.  Two formats are handled:

    Format 1 — wrapped object with name field:
        {"name": "write_file", "arguments": {"file_path": "...", "content": "..."}}

    Format 2 — inline "tool_name: {json_args}" (e.g. qwen-coder via vLLM with
    qwen3_xml parser when tool calls leak through as plain text):
        glob: {"pattern": "**/*"}

    Scans backwards from the end of the text and peels off any consecutive
    tool-call blocks.

    Returns (clean_text, list_of_call_dicts) where each call dict has
    "name" and "arguments" (a JSON string) mirroring the buffer format used
    in _stream_response_local.
    """
    import json

    extracted: list[dict] = []
    decoder = json.JSONDecoder()

    # Pass 1: {"name": "tool", "arguments": {...}} format
    # Uses raw_decode so JSON embedded in the middle of prose (with text both
    # before and after) is detected correctly.  json.loads(text[pos:]) fails
    # when there is trailing text after the closing brace; raw_decode does not.
    while True:
        # Try each '{' from right to left until we find a valid tool-call JSON.
        # This handles models that embed Python code (containing '{' chars inside
        # string values) before the actual tool-call object.
        search_end = len(text)
        call_found = False
        while search_end > 0:
            last_brace = text.rfind('{', 0, search_end)
            if last_brace == -1:
                break
            try:
                obj, _end = decoder.raw_decode(text, last_brace)
            except json.JSONDecodeError:
                # This '{' is not the start of valid JSON — try the one before it
                search_end = last_brace
                continue
            if not isinstance(obj, dict):
                search_end = last_brace
                continue
            name = obj.get("name", "")
            if name not in known_tools:
                # Valid JSON but not a tool call (e.g. the arguments sub-object).
                # Keep searching leftward — the enclosing tool-call object may be
                # further to the left.
                search_end = last_brace
                continue
            args = obj.get("arguments") or obj.get("input") or {}
            extracted.append({
                "name": name,
                "arguments": json.dumps(args) if isinstance(args, dict) else (args or "{}"),
            })
            # Discard from last_brace onwards (the JSON blob plus any trailing
            # commentary the model appended after it).
            text = text[:last_brace].rstrip()
            call_found = True
            break
        if not call_found:
            break

    # Pass 2: "tool_name: {json_args}" inline format.
    # Only attempted when pass 1 found nothing, to avoid false positives on
    # model responses that happen to contain JSON with a "name" field.
    if not extracted:
        while True:
            call_found = False
            # Find the rightmost "known_tool_name:" marker and parse the JSON
            # object that immediately follows it.
            best_pos = -1
            best_tool: str | None = None
            best_json_start = -1

            for tool_name in known_tools:
                marker = tool_name + ":"
                pos = text.rfind(marker)
                if pos == -1:
                    continue
                # The marker must be at the start of the text or at the start
                # of a line to avoid false matches inside prose.
                if pos > 0 and text[pos - 1] not in "\n\r":
                    continue
                # Find the opening brace of the arguments object.
                json_start = text.find("{", pos + len(marker))
                if json_start == -1:
                    continue
                if pos > best_pos:
                    best_pos = pos
                    best_tool = tool_name
                    best_json_start = json_start

            if best_tool is not None:
                try:
                    obj, _ = decoder.raw_decode(text, best_json_start)
                    if isinstance(obj, dict):
                        extracted.append({
                            "name": best_tool,
                            "arguments": json.dumps(obj),
                        })
                        text = text[:best_pos].rstrip()
                        call_found = True
                except json.JSONDecodeError:
                    pass

            if not call_found:
                break

    return text, list(reversed(extracted))  # restore original call order


class Agent:
    """Streaming Agent CLI agent."""

    def __init__(self, config: Config):
        self.config = config
        self.messages: list[dict] = []
        self.cost_tracker = CostTracker(model=config.model)

        # Always initialize both clients when credentials are available so that
        # switching models at runtime (e.g. /model claude-sonnet-4-6) works
        # without needing to restart the agent.
        self.client = anthropic.Anthropic(api_key=config.api_key) if config.api_key else None
        if config.vllm_base_url:
            import httpx
            from openai import OpenAI
            self._local_client = OpenAI(
                base_url=config.vllm_base_url,
                api_key="not-needed",
                http_client=httpx.Client(verify=False),
            )
        else:
            self._local_client = None

        # Track which files have been read this session (for read-before-edit)
        self.files_read: set[str] = set()

        # Track actual token usage from API for context window management
        self.last_input_tokens: int = 0
        self.last_output_tokens: int = 0

        # Interruption flag
        self._interrupted = False

        # Set bash working directory
        set_cwd(str(config.cwd))

        # Initialize task manager (loads persisted tasks from .agentcli/tasks.json)
        init_task_manager(config.cwd)

        # Give subagents access to credentials, model, and local backend if set
        set_agent_config(config.api_key, config.model, config.vllm_base_url)

        # Set project cwd for skill discovery
        set_skills_cwd(config.cwd)

        # Load AGENT.md
        self._agent_md = load_agent_md(config.cwd, config.git.root)

    def _system_prompt(self) -> list[dict]:
        """Build system prompt as list of content blocks with cache_control."""
        return build_system_prompt(self.config, self._agent_md)

    def _resolve_path(self, path_str: str) -> str:
        """Resolve relative paths against the working directory."""
        p = Path(path_str)
        if not p.is_absolute():
            return str(self.config.cwd / p)
        return path_str

    def _check_read_before_edit(self, tool_name: str, tool_input: dict) -> str | None:
        """Check if a file was read before editing. Returns error message or None."""
        if tool_name not in ("edit_file", "write_file"):
            return None

        file_path = tool_input.get("file_path", tool_input.get("path", ""))
        if not file_path:
            return None

        resolved = self._resolve_path(file_path)

        # write_file to a new file is OK
        if tool_name == "write_file" and not Path(resolved).exists():
            return None

        if resolved not in self.files_read:
            return (
                f"Error: You must read {file_path} before editing it. "
                "Use the read_file tool first to understand the current content."
            )
        return None

    def _track_file_read(self, tool_name: str, tool_input: dict, resolved_input: dict):
        """Track files that have been read."""
        if tool_name == "read_file":
            path = resolved_input.get("file_path", resolved_input.get("path", ""))
            if path:
                self.files_read.add(path)
        elif tool_name == "grep":
            # grep on a specific file counts as reading it
            path = resolved_input.get("path", "")
            if path and Path(path).is_file():
                self.files_read.add(path)

    def interrupt(self):
        """Signal the agent to stop streaming."""
        self._interrupted = True

    # Per-model output token caps (models with limits below our default 16 384)
    _MAX_TOKENS_CAPS: dict[str, int] = {
        "claude-3-haiku-20240307": 4096,
        "claude-3-5-haiku-20241022": 8192,
        "claude-3-5-sonnet-20241022": 8192,
    }

    def _effective_max_tokens(self) -> int:
        """Return max_tokens capped to what the current model supports.

        For local vLLM models the context window is shared between input and
        output tokens.  We cap max_tokens so that input + output never exceeds
        the window.  We use last_input_tokens (from the previous turn) as a
        conservative estimate; when there is no prior measurement we reserve
        half the context window for input.
        """
        cap = self._MAX_TOKENS_CAPS.get(self.config.model)
        base = min(self.config.max_tokens, cap) if cap else self.config.max_tokens

        if self.config.is_local:
            base = min(base, 32768)
            if self.config.vllm_context_length:
                ctx = self.config.vllm_context_length
                input_estimate = self.last_input_tokens if self.last_input_tokens > 0 else ctx // 2
                # Leave a 256-token safety buffer on top of estimated input usage
                available = max(256, ctx - input_estimate - 256)
                base = min(base, available)

        return base

    def _thinking_param(self) -> dict | None:
        """Return the thinking parameter for the Anthropic API, or None.

        - claude-3-*: no thinking support at all
        - claude-*-4-6 / haiku-4-5: use adaptive thinking (recommended)
        - other claude-4: use classic enabled thinking
        """
        model = self.config.model
        if "claude-3-" in model:
            return None
        # Only the claude-*-4-6 family supports adaptive thinking
        if model.endswith("-4-6"):
            # Adaptive thinking: model decides whether/how much to think.
            # budget_tokens is not supported for this type.
            return {"type": "adaptive"}
        return {"type": "enabled", "budget_tokens": self.config.thinking_budget}

    # Context window size by backend
    _LOCAL_MAX_CONTEXT_TOKENS = 32768

    def _context_usage_ratio(self) -> float:
        """Estimate context usage as a ratio of max."""
        if self.last_input_tokens > 0:
            limit = self._LOCAL_MAX_CONTEXT_TOKENS if self.config.is_local else MAX_CONTEXT_TOKENS
            return (self.last_input_tokens + self.last_output_tokens) / limit
        return 0.0

    _MICROCOMPACT_KEEP = 200  # chars to keep from each end of a truncated tool result
    _MICROCOMPACT_MIN_RESULTS = 3  # don't truncate until at least this many tool results exist

    def _microcompact(self) -> None:
        """In-place truncation of old tool results when many have accumulated.

        Runs before every API call — no network, no new messages, just string
        trimming. Keeps the most-recent N results intact and trims everything
        older than that, preventing token bloat during long agentic runs.
        """
        # Count how many user messages contain tool results
        tool_result_msgs = [
            m for m in self.messages
            if m["role"] == "user"
            and isinstance(m.get("content"), list)
            and any(
                isinstance(b, dict) and b.get("type") == "tool_result"
                for b in m["content"]
            )
        ]

        if len(tool_result_msgs) <= self._MICROCOMPACT_MIN_RESULTS:
            return

        # Truncate all but the last N result messages
        to_truncate = tool_result_msgs[:-self._MICROCOMPACT_MIN_RESULTS]
        keep = self._MICROCOMPACT_KEEP

        for m in to_truncate:
            for block in m["content"]:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                content = block.get("content", "")
                if isinstance(content, str) and len(content) > keep * 2:
                    block["content"] = (
                        content[:keep]
                        + f"\n…[{len(content) - keep * 2} chars microcompacted]…\n"
                        + content[-keep:]
                    )

    def _drain_background_notifications(self) -> None:
        """Inject completed background task results into the conversation.

        Background tasks started with bash run_in_background=true finish
        asynchronously. This preflight step surfaces their output as a user
        message so the model learns about the results on the next API call.
        """
        notifications = drain_background_tasks()
        if notifications:
            self.messages.append({
                "role": "user",
                "content": f"[Background tasks completed]\n\n{notifications}",
            })

    def _preflight(self) -> None:
        """Run lightweight state-sync before each API call.

        Order matters:
          1. Microcompact — trim bloated tool results (cheap, no I/O)
          2. Drain bg notifications — surface finished async work
        """
        self._microcompact()
        self._drain_background_notifications()

    def run_turn(self, user_message: str) -> Generator[AgentEvent, None, None]:
        """Run a single conversational turn with streaming.

        Yields AgentEvent objects as they occur. Handles tool use loops
        internally until the model produces end_turn or is interrupted.
        """
        self._interrupted = False
        self.messages.append({"role": "user", "content": user_message})
        self.cost_tracker.reset_turn()

        # Context window management based on actual API token counts
        usage_ratio = self._context_usage_ratio()
        if usage_ratio >= COMPACT_AUTO_THRESHOLD:
            yield AgentEvent("warning",
                f"Context is {usage_ratio:.0%} full — auto-compacting conversation...")
            try:
                compact_client = self._local_client if self.config.is_local else self.client
                self.messages = summarize_conversation(
                    compact_client, self.messages, self.config.model,
                    cwd=str(self.config.cwd),
                )
                yield AgentEvent("warning", "Conversation compacted successfully.")
            except Exception as e:
                yield AgentEvent("warning", f"Auto-compact failed: {e}")
        elif usage_ratio >= COMPACT_WARNING_THRESHOLD:
            yield AgentEvent("warning",
                f"Context is {usage_ratio:.0%} full. Consider using /compact.")

        while not self._interrupted:
            self._preflight()
            try:
                yield from self._stream_response()
            except InterruptedError:
                yield AgentEvent("interrupted", "Generation interrupted by user.")
                break

            if self._interrupted:
                yield AgentEvent("interrupted", "Generation interrupted by user.")
                break

            # Check if the last assistant message has tool_use blocks
            last_msg = self.messages[-1] if self.messages else None
            if not last_msg or last_msg["role"] != "assistant":
                break

            tool_use_blocks = [
                b for b in last_msg["content"]
                if isinstance(b, dict) and b.get("type") == "tool_use"
            ]

            if not tool_use_blocks:
                break

            # Execute tools and add results
            tool_results = []
            for block in tool_use_blocks:
                if self._interrupted:
                    break

                tool_name = block["name"]
                tool_input = block["input"]

                yield AgentEvent("tool_call", {"name": tool_name, "input": tool_input})

                # Permission check
                allowed, deny_msg = check_permission(tool_name, tool_input)
                if not allowed:
                    yield AgentEvent("tool_denied", {"name": tool_name, "message": deny_msg})
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block["id"],
                        "content": deny_msg,
                        "is_error": True,
                    })
                    continue

                # Resolve paths
                resolved_input = dict(tool_input)
                for key in ("file_path", "path", "directory", "notebook_path", "cwd"):
                    if key in resolved_input and isinstance(resolved_input[key], str):
                        resolved_input[key] = self._resolve_path(resolved_input[key])

                # Read-before-edit enforcement
                edit_error = self._check_read_before_edit(tool_name, tool_input)
                if edit_error:
                    result = ToolResult(edit_error, is_error=True)
                else:
                    # Execute the tool
                    handler = TOOL_HANDLERS.get(tool_name)
                    if handler:
                        try:
                            result = handler(**resolved_input)
                        except Exception as e:
                            result = ToolResult(f"Tool error: {e}", is_error=True)
                    else:
                        result = ToolResult(f"Unknown tool: {tool_name}", is_error=True)

                    # Track file reads
                    if not result.is_error:
                        self._track_file_read(tool_name, tool_input, resolved_input)

                yield AgentEvent("tool_result", {
                    "name": tool_name,
                    "output": result.output,
                    "is_error": result.is_error,
                })

                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block["id"],
                    "content": result.output,
                    "is_error": result.is_error,
                })

            if tool_results:
                self.messages.append({"role": "user", "content": tool_results})

        yield AgentEvent("done")

    def _stream_response(self) -> Generator[AgentEvent, None, None]:
        """Dispatch to the appropriate backend stream method."""
        if self.config.is_local:
            yield from self._stream_response_local()
        else:
            yield from self._stream_response_anthropic()

    def _stream_response_local(self) -> Generator[AgentEvent, None, None]:
        """Stream a response from the local vLLM server via OpenAI-compatible API.

        Converts internal Anthropic-format messages to OpenAI format before the
        call, then converts the streamed tool calls back to Anthropic format so
        the rest of the agent loop stays unchanged.
        """
        import json

        system_text = build_system_prompt_string(self.config, self._agent_md)
        openai_messages = [{"role": "system", "content": system_text}]
        openai_messages.extend(to_openai_messages(self.messages))
        openai_tools = to_openai_tools(TOOLS)

        assistant_content: list[dict] = []
        current_text = ""
        text_started = False
        # Accumulate streaming tool call chunks by index
        tool_calls_buffer: dict[int, dict] = {}
        _usage_seen = False  # guard against double-counting if usage appears on both a content chunk and an empty chunk

        try:
            stream = self._local_client.chat.completions.create(
                model=self.config.model,
                messages=openai_messages,
                tools=openai_tools,
                tool_choice="auto",
                stream=True,
                max_tokens=self._effective_max_tokens(),
                stream_options={"include_usage": True},
            )

            try:
                for chunk in stream:
                    if self._interrupted:
                        break

                    # Usage chunk — vLLM may send it on the last content chunk
                    # (with choices) or as a standalone empty-choices chunk.
                    # Capture it either way to avoid missing token counts.
                    if chunk.usage and not _usage_seen:
                        _usage_seen = True
                        self.last_input_tokens = chunk.usage.prompt_tokens
                        self.last_output_tokens = chunk.usage.completion_tokens
                        self.cost_tracker.add_usage(
                            chunk.usage.prompt_tokens,
                            chunk.usage.completion_tokens,
                        )
                        yield AgentEvent("usage", {
                            "input_tokens": chunk.usage.prompt_tokens,
                            "output_tokens": chunk.usage.completion_tokens,
                            "cache_read": 0,
                            "cache_creation": 0,
                        })

                    if not chunk.choices:
                        continue

                    delta = chunk.choices[0].delta

                    # Streaming text
                    if delta.content:
                        if not text_started:
                            yield AgentEvent("text_start")
                            text_started = True
                        current_text += delta.content
                        yield AgentEvent("text_delta", delta.content)

                    # Streaming tool call arguments
                    if delta.tool_calls:
                        for tc in delta.tool_calls:
                            buf = tool_calls_buffer.setdefault(
                                tc.index, {"id": "", "name": "", "arguments": ""}
                            )
                            if tc.id:
                                buf["id"] = tc.id
                            if tc.function:
                                if tc.function.name:
                                    buf["name"] = tc.function.name
                                if tc.function.arguments:
                                    buf["arguments"] += tc.function.arguments

            except KeyboardInterrupt:
                self._interrupted = True
                if current_text:
                    assistant_content.append({
                        "type": "text",
                        "text": current_text + "\n\n[interrupted]",
                    })
                if text_started:
                    yield AgentEvent("text_stop")

        except KeyboardInterrupt:
            self._interrupted = True
            raise InterruptedError()

        except Exception as e:
            yield AgentEvent("error", f"Local model error: {e}")
            assistant_content.append({"type": "text", "text": f"[Local Model Error: {e}]"})

        else:
            if text_started:
                # Fallback: if the model emitted a tool call as JSON text instead
                # of using the structured tool-calling API, extract it here.
                if not tool_calls_buffer and current_text:
                    current_text, inline_calls = _extract_tool_calls_from_text(
                        current_text, set(TOOL_HANDLERS.keys())
                    )
                    for i, call in enumerate(inline_calls):
                        tool_calls_buffer[i] = {
                            "id": f"inline_{i}",
                            "name": call["name"],
                            "arguments": call["arguments"],
                        }
                if current_text:
                    assistant_content.append({"type": "text", "text": current_text})
                yield AgentEvent("text_stop")

            # Convert accumulated tool calls to Anthropic format for the tool loop
            for idx in sorted(tool_calls_buffer.keys()):
                buf = tool_calls_buffer[idx]
                try:
                    tool_input = json.loads(buf["arguments"]) if buf["arguments"] else {}
                except json.JSONDecodeError:
                    tool_input = {}
                assistant_content.append({
                    "type": "tool_use",
                    "id": buf["id"] or f"local_{idx}",
                    "name": buf["name"],
                    "input": tool_input,
                })

        if assistant_content:
            self.messages.append({"role": "assistant", "content": assistant_content})

    def _stream_response_anthropic(self) -> Generator[AgentEvent, None, None]:
        """Stream a single API response, collecting content blocks.

        Handles Ctrl+C gracefully by catching KeyboardInterrupt and closing
        the stream cleanly.
        """
        assistant_content: list[dict] = []
        current_block_type: str | None = None
        current_text = ""
        current_thinking = ""

        # Usage captured directly from stream events (message_start / message_delta).
        # This avoids depending on get_final_message() for usage data, which can
        # fail silently and leave last_input_tokens at 0.
        _input_tokens: int = 0
        _output_tokens: int = 0
        _cache_read: int = 0
        _cache_creation: int = 0

        stream_kwargs: dict = {
            "model": self.config.model,
            "max_tokens": self._effective_max_tokens(),
            "system": self._system_prompt(),
            "tools": TOOLS,
            "messages": self.messages,
        }
        thinking_param = self._thinking_param()
        if thinking_param:
            stream_kwargs["thinking"] = thinking_param

        try:
            with self.client.messages.stream(**stream_kwargs) as stream:
                try:
                    for event in stream:
                        # Check interruption flag
                        if self._interrupted:
                            break

                        match event.type:
                            case "message_start":
                                u = event.message.usage
                                _input_tokens = u.input_tokens
                                _cache_read = getattr(u, "cache_read_input_tokens", 0) or 0
                                _cache_creation = getattr(u, "cache_creation_input_tokens", 0) or 0

                            case "message_delta":
                                _output_tokens = event.usage.output_tokens
                                # message_delta carries cumulative cache counts; prefer if present
                                cr = getattr(event.usage, "cache_read_input_tokens", 0) or 0
                                cc = getattr(event.usage, "cache_creation_input_tokens", 0) or 0
                                if cr:
                                    _cache_read = cr
                                if cc:
                                    _cache_creation = cc

                            case "content_block_start":
                                block = event.content_block
                                if block.type == "thinking":
                                    current_block_type = "thinking"
                                    current_thinking = ""
                                    yield AgentEvent("thinking_start")
                                elif block.type == "text":
                                    current_block_type = "text"
                                    current_text = ""
                                    yield AgentEvent("text_start")
                                elif block.type == "tool_use":
                                    current_block_type = "tool_use"

                            case "content_block_delta":
                                delta = event.delta
                                if hasattr(delta, "thinking") and delta.thinking:
                                    current_thinking += delta.thinking
                                    yield AgentEvent("thinking_delta", delta.thinking)
                                elif hasattr(delta, "text") and delta.text:
                                    current_text += delta.text
                                    yield AgentEvent("text_delta", delta.text)

                            case "content_block_stop":
                                if current_block_type == "thinking":
                                    if current_thinking:
                                        assistant_content.append({
                                            "type": "thinking",
                                            "thinking": current_thinking,
                                        })
                                    yield AgentEvent("thinking_stop")
                                elif current_block_type == "text":
                                    if current_text:
                                        assistant_content.append({
                                            "type": "text",
                                            "text": current_text,
                                        })
                                    yield AgentEvent("text_stop")
                                current_block_type = None

                            case "message_stop":
                                pass

                except KeyboardInterrupt:
                    # Graceful interruption — save what we have so far
                    self._interrupted = True
                    if current_text:
                        assistant_content.append({
                            "type": "text",
                            "text": current_text + "\n\n[interrupted]",
                        })
                    yield AgentEvent("text_stop")

                # Emit usage from stream-captured data — reliable even if
                # get_final_message() below fails.
                if not self._interrupted and _input_tokens:
                    self.last_input_tokens = _input_tokens + _cache_read + _cache_creation
                    self.last_output_tokens = _output_tokens
                    self.cost_tracker.add_usage(
                        _input_tokens, _output_tokens, _cache_read, _cache_creation,
                    )
                    yield AgentEvent("usage", {
                        "input_tokens": _input_tokens,
                        "output_tokens": _output_tokens,
                        "cache_read": _cache_read,
                        "cache_creation": _cache_creation,
                    })

                # Rebuild assistant_content from the final message to capture all
                # fields (especially thinking.signature and tool_use.input).
                # Usage is NOT read here — it was already captured from the stream.
                if not self._interrupted:
                    try:
                        final = stream.get_final_message()
                        assistant_content = []
                        for block in final.content:
                            if block.type == "thinking":
                                entry = {
                                    "type": "thinking",
                                    "thinking": block.thinking,
                                }
                                if hasattr(block, "signature") and block.signature:
                                    entry["signature"] = block.signature
                                assistant_content.append(entry)
                            elif block.type == "text":
                                assistant_content.append({
                                    "type": "text",
                                    "text": block.text,
                                })
                            elif block.type == "tool_use":
                                assistant_content.append({
                                    "type": "tool_use",
                                    "id": block.id,
                                    "name": block.name,
                                    "input": block.input,
                                })
                    except Exception:
                        pass  # streaming-captured content is the fallback

        except KeyboardInterrupt:
            self._interrupted = True
            raise InterruptedError()

        except anthropic.APIError as e:
            yield AgentEvent("error", f"API error: {e}")
            assistant_content.append({
                "type": "text",
                "text": f"[API Error: {e}]",
            })

        except anthropic.APIConnectionError as e:
            yield AgentEvent("error", f"Connection error: {e}")
            assistant_content.append({
                "type": "text",
                "text": f"[Connection Error: {e}]",
            })

        # Store the assistant message (even partial ones from interruption)
        if assistant_content:
            self.messages.append({"role": "assistant", "content": assistant_content})
