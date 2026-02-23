"""The /help command."""

from agentcli.ui.theme import console


def run(args: str, context: dict):
    console.print()
    console.print("  [bold]Available commands:[/bold]")
    console.print()
    console.print("  [cyan]/help[/cyan]           Show this help message")
    console.print("  [cyan]/clear[/cyan]          Clear conversation history")
    console.print("  [cyan]/compact[/cyan]        Summarize conversation to save context")
    console.print("  [cyan]/model[/cyan] [name]   Show or switch the current model")
    console.print("  [cyan]/cost[/cyan]           Show token usage and cost breakdown")
    console.print("  [cyan]/init[/cyan]           Create an AGENT.md file in the current directory")
    console.print("  [cyan]/tasks[/cyan]          List current session tasks")
    console.print("  [cyan]/exit[/cyan]           Exit the application")
    console.print()
    console.print("  [dim]Type your prompt and press Enter to send.[/dim]")
    console.print("  [dim]Press Escape+Enter for multiline input.[/dim]")
    console.print("  [dim]Press Ctrl+D or type /exit to quit.[/dim]")
    console.print()
