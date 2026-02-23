"""CLI entry point, REPL loop, slash command dispatch.

Handles:
- Argument parsing
- Interactive REPL with prompt_toolkit
- Non-interactive one-shot mode (-p)
- Slash command routing
- Streaming event rendering with spinner
- Graceful Ctrl+C interruption
"""

import argparse
import signal
import sys
from pathlib import Path

# Load .env file if present (before any config reads)
try:
    from dotenv import load_dotenv
    load_dotenv(Path.cwd() / ".env")
except ImportError:
    # python-dotenv not installed — fall back to manual .env loading
    _env_file = Path.cwd() / ".env"
    if _env_file.is_file():
        import os
        for line in _env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                os.environ.setdefault(key, value)

from agentcli.config import Config
from agentcli.agent import Agent, AgentEvent
from agentcli.ui.theme import console
from agentcli.ui.banner import print_banner
from agentcli.ui.render import StreamRenderer
from agentcli.ui.input import create_session, get_input
from agentcli.commands import dispatch, get_command_specs


def run_agent_turn(agent: Agent, user_input: str, renderer: StreamRenderer):
    """Run a single agent turn, rendering events as they stream in."""
    renderer.start_spinner()

    # Set up Ctrl+C to interrupt the agent gracefully
    original_handler = signal.getsignal(signal.SIGINT)

    def interrupt_handler(signum, frame):
        agent.interrupt()
        renderer.cleanup()
        renderer.show_interrupted()

    signal.signal(signal.SIGINT, interrupt_handler)

    try:
        for event in agent.run_turn(user_input):
            match event.type:
                # Thinking
                case "thinking_start":
                    renderer.stop_spinner()
                    renderer.start_thinking()
                case "thinking_delta":
                    renderer.add_thinking_delta(event.data)
                case "thinking_stop":
                    renderer.stop_thinking()

                # Text streaming
                case "text_start":
                    renderer.stop_spinner()
                    renderer.start_text()
                case "text_delta":
                    renderer.add_text_delta(event.data)
                case "text_stop":
                    renderer.stop_text()

                # Tool execution
                case "tool_call":
                    renderer.show_tool_call(event.data["name"], event.data["input"])
                    renderer.start_spinner()
                case "tool_result":
                    renderer.stop_spinner()
                    renderer.show_tool_result(
                        event.data["output"],
                        event.data.get("is_error", False),
                    )
                case "tool_denied":
                    renderer.stop_spinner()
                    renderer.show_permission_denied(
                        event.data["name"], event.data["message"],
                    )

                # Status
                case "warning":
                    renderer.show_warning(event.data)
                case "error":
                    renderer.stop_spinner()
                    renderer.show_error(event.data)
                case "interrupted":
                    renderer.cleanup()
                    renderer.show_interrupted()
                case "usage":
                    pass  # Tracked internally by cost_tracker
                case "done":
                    renderer.stop_spinner()
                    renderer.show_cost(agent.cost_tracker.format_turn())
    finally:
        # Restore original signal handler
        signal.signal(signal.SIGINT, original_handler)
        renderer.cleanup()


def main():
    parser = argparse.ArgumentParser(
        description="Agent CLI - AI coding agent in your terminal",
    )
    parser.add_argument(
        "--model", "-m",
        default=None,
        help="Model to use (default: claude-sonnet-4-6)",
    )
    parser.add_argument(
        "--api-key", "-k",
        default=None,
        help="Anthropic API key (or set ANTHROPIC_API_KEY)",
    )
    parser.add_argument(
        "--cwd", "-d",
        default=None,
        help="Working directory (default: current directory)",
    )
    parser.add_argument(
        "--prompt", "-p",
        default=None,
        help="Run a single prompt non-interactively and exit",
    )
    parser.add_argument(
        "--thinking-budget", "-t",
        type=int,
        default=None,
        help="Extended thinking token budget (default: 10000)",
    )
    parser.add_argument(
        "--vllm-url",
        default=None,
        help="vLLM server base URL (e.g. http://localhost:8000/v1). Enables local model mode.",
    )
    args = parser.parse_args()

    # Build config
    config_kwargs = {}
    if args.model:
        config_kwargs["model"] = args.model
    if args.api_key:
        config_kwargs["api_key"] = args.api_key
    if args.cwd:
        config_kwargs["cwd"] = args.cwd
    if args.thinking_budget:
        config_kwargs["thinking_budget"] = args.thinking_budget
    if args.vllm_url:
        config_kwargs["vllm_base_url"] = args.vllm_url

    config = Config(**config_kwargs)

    if not config.api_key and not config.is_local:
        console.print("[error]Error: ANTHROPIC_API_KEY not set. Use --api-key, set the env var, or use --vllm-url for a local model.[/error]")
        sys.exit(1)

    agent = Agent(config)
    renderer = StreamRenderer()

    # Non-interactive (one-shot) mode
    if args.prompt:
        try:
            run_agent_turn(agent, args.prompt, renderer)
        except KeyboardInterrupt:
            renderer.cleanup()
            console.print("\n[dim]Interrupted.[/dim]")
        return

    # Interactive REPL
    print_banner(config)

    session = create_session(get_command_specs())
    cmd_context = {"agent": agent}

    try:
        while True:
            user_input = get_input(session)

            if user_input is None:
                # EOF / Ctrl-D
                break

            user_input = user_input.strip()
            if not user_input:
                continue

            if user_input.lower() in ("exit", "quit", "/exit", "/quit"):
                break

            # Slash commands
            if user_input.startswith("/"):
                dispatch(user_input, cmd_context)
                continue

            # Run agent turn
            run_agent_turn(agent, user_input, renderer)

    except KeyboardInterrupt:
        pass
    finally:
        renderer.cleanup()
        console.print()
        console.print(f"  {agent.cost_tracker.format_session()}")
        console.print()


if __name__ == "__main__":
    main()
