"""The /init command - create AGENT.md."""

from pathlib import Path
from agentcli.ui.theme import console

TEMPLATE = """\
# Project Instructions

<!-- Add project-specific instructions for Agent CLI here. -->
<!-- This file is loaded into the system prompt automatically. -->

## Code Style

## Testing

## Architecture
"""


def run(args: str, context: dict):
    agent = context.get("agent")
    cwd = Path(agent.config.cwd) if agent else Path.cwd()
    target = cwd / "AGENT.md"

    if target.exists():
        console.print(f"  [warning]AGENT.md already exists at {target}[/warning]")
        return

    target.write_text(TEMPLATE)
    console.print(f"  [success]Created {target}[/success]")
    console.print("  [dim]Edit this file to add project-specific instructions.[/dim]")
