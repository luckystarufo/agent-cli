"""The /cost command."""

from agentcli.ui.theme import console


def run(args: str, context: dict):
    agent = context.get("agent")
    if not agent:
        console.print("  [error]No active agent.[/error]")
        return

    console.print()
    console.print(f"  {agent.cost_tracker.format_session()}")
    console.print()
