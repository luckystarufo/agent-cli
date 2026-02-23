"""Task tool - spawns a specialized subagent with its own tool-use loop.

Implements the same pattern as's Task tool (s04). Supports agent types:
  bash          - command execution only
  general-purpose - all tools
  Explore       - read-only tools (no writes, no shell)
  Plan          - same as Explore, focused on architecture
"""

import os
import json
import anthropic

from agentcli.tools.base import ToolResult
from agentcli.openai_compat import to_openai_messages, to_openai_tools


# Set by Agent.__init__ so subagents share the same credentials
_api_key: str = ""
_model: str = "claude-sonnet-4-6"
_vllm_base_url: str = ""


def set_agent_config(api_key: str, model: str, vllm_base_url: str = ""):
    global _api_key, _model, _vllm_base_url
    _api_key = api_key
    _model = model
    _vllm_base_url = vllm_base_url


_AGENT_SYSTEM: dict[str, str] = {
    "bash": (
        "You are a command execution specialist. "
        "Run bash commands to complete the task. Be concise and focused."
    ),
    "general-purpose": (
        "You are a general-purpose agent. "
        "Use all available tools to research, explore, and complete the task thoroughly."
    ),
    "Explore": (
        "You are a codebase exploration specialist. "
        "Read files, search code, and answer questions about the codebase. "
        "Be thorough and cite specific file paths and line numbers."
    ),
    "Plan": (
        "You are a software architect. "
        "Explore the codebase, then return a clear, step-by-step implementation plan. "
        "Identify key files, trade-offs, and ordered steps."
    ),
}

TASK_TOOL_DEF = {
    "name": "task",
    "description": (
        "Launch a specialized subagent to handle complex, multi-step tasks. "
        "The subagent runs its own tool-use loop to completion and returns its final response. "
        "Use for tasks that would clutter the main context or can run in parallel. "
        "Agent types: bash (shell only), general-purpose (all tools), "
        "Explore (read-only codebase search), Plan (architecture planning)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "subagent_type": {
                "type": "string",
                "enum": ["bash", "general-purpose", "Explore", "Plan"],
                "description": "The specialized agent type to spawn.",
            },
            "prompt": {
                "type": "string",
                "description": "The task prompt for the subagent.",
            },
            "description": {
                "type": "string",
                "description": "Short description (3-5 words) of what the agent will do.",
            },
        },
        "required": ["subagent_type", "prompt"],
    },
}


def _tools_for(subagent_type: str) -> list[dict]:
    """Return the tool schema list appropriate for the given agent type.

    Imports are deferred to avoid circular dependencies at module load time.
    """
    from agentcli.tools import TOOLS, READ_ONLY_TOOLS
    from agentcli.tools.bash_tool import TOOL_DEF as BASH_DEF

    if subagent_type == "bash":
        return [BASH_DEF]
    elif subagent_type in ("Explore", "Plan"):
        return [t for t in TOOLS if t["name"] in READ_ONLY_TOOLS]
    else:
        return list(TOOLS)


def _exec_tool(name: str, input_: dict) -> ToolResult:
    """Execute a tool by name, importing handlers lazily."""
    from agentcli.tools import TOOL_HANDLERS
    handler = TOOL_HANDLERS.get(name)
    if handler:
        try:
            return handler(**input_)
        except Exception as e:
            return ToolResult(f"Tool error: {e}", is_error=True)
    return ToolResult(f"Unknown tool: {name}", is_error=True)


def handle(subagent_type: str, prompt: str, description: str = "", **kwargs) -> ToolResult:
    if _vllm_base_url:
        return _handle_local(subagent_type, prompt)
    return _handle_anthropic(subagent_type, prompt)


def _handle_anthropic(subagent_type: str, prompt: str) -> ToolResult:
    api_key = _api_key or os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        return ToolResult("Error: No API key available for subagent.", is_error=True)

    client = anthropic.Anthropic(api_key=api_key)
    tools = _tools_for(subagent_type)
    system = _AGENT_SYSTEM.get(subagent_type, _AGENT_SYSTEM["general-purpose"])
    messages: list[dict] = [{"role": "user", "content": prompt}]

    MAX_TURNS = 30
    for _ in range(MAX_TURNS):
        response = client.messages.create(
            model=_model,
            max_tokens=8096,
            system=system,
            tools=tools,
            messages=messages,
        )

        assistant_content: list[dict] = []
        for block in response.content:
            if block.type == "text":
                assistant_content.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                assistant_content.append({
                    "type": "tool_use",
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                })

        messages.append({"role": "assistant", "content": assistant_content})

        if response.stop_reason == "end_turn":
            for block in reversed(response.content):
                if block.type == "text":
                    return ToolResult(f"[{subagent_type} subagent]\n\n{block.text}")
            return ToolResult(f"[{subagent_type} subagent] Task completed (no text output).")

        tool_results: list[dict] = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            result = _exec_tool(block.name, block.input)
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": result.output,
                "is_error": result.is_error,
            })

        if tool_results:
            messages.append({"role": "user", "content": tool_results})

    return ToolResult(
        f"[{subagent_type} subagent] Reached max turns (30) without completing.",
        is_error=True,
    )


def _handle_local(subagent_type: str, prompt: str) -> ToolResult:
    """Run a subagent loop against the local vLLM server."""
    import httpx
    from openai import OpenAI
    client = OpenAI(base_url=_vllm_base_url, api_key="not-needed",
                    http_client=httpx.Client(verify=False))
    anthropic_tools = _tools_for(subagent_type)
    openai_tools = to_openai_tools(anthropic_tools)
    system = _AGENT_SYSTEM.get(subagent_type, _AGENT_SYSTEM["general-purpose"])
    # Keep messages in Anthropic format internally; convert before each API call
    messages: list[dict] = [{"role": "user", "content": prompt}]

    MAX_TURNS = 30
    for _ in range(MAX_TURNS):
        openai_msgs = [{"role": "system", "content": system}]
        openai_msgs.extend(to_openai_messages(messages))

        response = client.chat.completions.create(
            model=_model,
            max_tokens=8096,
            messages=openai_msgs,
            tools=openai_tools,
            tool_choice="auto",
        )

        choice = response.choices[0]
        msg = choice.message

        # Convert response back to Anthropic format for internal storage
        assistant_content: list[dict] = []
        if msg.content:
            assistant_content.append({"type": "text", "text": msg.content})
        if msg.tool_calls:
            for tc in msg.tool_calls:
                try:
                    tool_input = json.loads(tc.function.arguments) if tc.function.arguments else {}
                except json.JSONDecodeError:
                    tool_input = {}
                assistant_content.append({
                    "type": "tool_use",
                    "id": tc.id,
                    "name": tc.function.name,
                    "input": tool_input,
                })

        messages.append({"role": "assistant", "content": assistant_content})

        if choice.finish_reason == "stop":
            for block in reversed(assistant_content):
                if block.get("type") == "text":
                    return ToolResult(f"[{subagent_type} subagent]\n\n{block['text']}")
            return ToolResult(f"[{subagent_type} subagent] Task completed (no text output).")

        # Execute tool calls
        tool_results: list[dict] = []
        for block in assistant_content:
            if block.get("type") != "tool_use":
                continue
            result = _exec_tool(block["name"], block["input"])
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block["id"],
                "content": result.output,
                "is_error": result.is_error,
            })

        if tool_results:
            messages.append({"role": "user", "content": tool_results})

    return ToolResult(
        f"[{subagent_type} subagent] Reached max turns (30) without completing.",
        is_error=True,
    )
