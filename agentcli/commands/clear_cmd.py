"""The /clear command."""

from agentcli.ui.theme import console


def run(args: str, context: dict):
    agent = context.get("agent")
    if agent:
        agent.messages.clear()
        agent.last_input_tokens = 0
    console.print("  [success]Conversation cleared.[/success]")
