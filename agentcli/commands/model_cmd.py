"""The /model command."""

from agentcli.ui.theme import console

# Ordered dict: model name → short description
KNOWN_MODELS: dict[str, str] = {
    "claude-opus-4-6":          "Opus 4.6 — most capable",
    "claude-sonnet-4-6":        "Sonnet 4.6 — recommended",
    "claude-haiku-4-5-20251001":"Haiku 4.5 — fastest",
    "claude-sonnet-4-20250514": "Sonnet 4",
    "claude-opus-4-20250514":   "Opus 4",
    "claude-3-haiku-20240307":  "3 Haiku — no extended thinking",
}


def run(args: str, context: dict):
    agent = context.get("agent")
    if not agent:
        console.print("  [error]No active agent.[/error]")
        return

    if args.strip():
        old = agent.config.model
        agent.config.model = args.strip()
        agent.cost_tracker.model = agent.config.model
        console.print(f"  Model changed: {old} → [bold]{agent.config.model}[/bold]")
    else:
        console.print(f"  Current model: [bold]{agent.config.model}[/bold]")
        console.print()
        console.print("  [dim]Usage: /model <model-name>[/dim]")
        console.print()
        console.print("  [dim]Available models:[/dim]")
        for name, desc in KNOWN_MODELS.items():
            console.print(f"  [dim]  {name:<30} ({desc})[/dim]")
