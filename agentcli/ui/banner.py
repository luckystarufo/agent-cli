"""Welcome screen."""

from agentcli.config import Config
from agentcli.ui.theme import console


def print_banner(config: Config):
    """Print the welcome banner."""
    console.print()
    console.print("  [banner.title]Agent CLI[/banner.title]  [dim](Python)[/dim]")
    console.print()
    console.print(f"  [banner.info]Model:[/banner.info]     {config.model}")
    if config.is_local:
        console.print(f"  [banner.info]Backend:[/banner.info]   {config.vllm_base_url} [dim](local)[/dim]")
    console.print(f"  [banner.info]Directory:[/banner.info] {config.cwd}")

    if config.git.is_repo:
        branch = config.git.branch
        dirty = " [warning]*[/warning]" if config.git.dirty else ""
        console.print(f"  [banner.info]Git:[/banner.info]       {branch}{dirty}")

    console.print()
    console.print("  [dim]Type your prompt, or /help for commands.[/dim]")
    console.print("  [dim]Press Enter to submit, Escape+Enter for newline.[/dim]")
    console.print()
