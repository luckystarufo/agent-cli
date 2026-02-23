"""The /compact command."""

from agentcli.ui.theme import console
from agentcli.compact import summarize_conversation, estimate_tokens


def run(args: str, context: dict):
    agent = context.get("agent")
    if not agent:
        console.print("  [error]No active agent.[/error]")
        return

    if len(agent.messages) < 2:
        console.print("  [dim]Nothing to compact.[/dim]")
        return

    console.print("  [dim]Compacting conversation...[/dim]")
    try:
        compact_client = agent._local_client if agent.config.is_local else agent.client
        agent.messages = summarize_conversation(
            compact_client, agent.messages, agent.config.model,
            cwd=str(agent.config.cwd),
        )
        agent.last_input_tokens = estimate_tokens(agent.messages)
        agent.last_output_tokens = 0
        console.print("  [success]Conversation compacted.[/success]")
    except Exception as e:
        console.print(f"  [error]Compact failed: {e}[/error]")
