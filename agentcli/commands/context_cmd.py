"""The /context command — show context window usage as a progress bar."""

from agentcli.agent import MAX_CONTEXT_TOKENS, COMPACT_WARNING_THRESHOLD, COMPACT_AUTO_THRESHOLD
from agentcli.ui.theme import console

_BAR_WIDTH = 40  # characters for the filled portion of the bar


def _make_bar(ratio: float, width: int = _BAR_WIDTH) -> tuple[str, str]:
    """Return (bar_markup, color) for the given fill ratio."""
    if ratio >= COMPACT_AUTO_THRESHOLD:
        color = "bold red"
    elif ratio >= COMPACT_WARNING_THRESHOLD:
        color = "bold yellow"
    else:
        color = "bold green"

    filled = round(ratio * width)
    empty = width - filled
    bar = "█" * filled + "░" * empty
    return bar, color


def run(args: str, context: dict):
    agent = context.get("agent")
    if not agent:
        console.print("  [error]No active agent.[/error]")
        return

    # Determine the effective context limit
    if agent.config.is_local and agent.config.vllm_context_length:
        limit = agent.config.vllm_context_length
    elif agent.config.is_local:
        limit = agent._LOCAL_MAX_CONTEXT_TOKENS
    else:
        limit = MAX_CONTEXT_TOKENS

    used = agent.last_input_tokens + agent.last_output_tokens
    ratio = used / limit if limit > 0 else 0.0

    bar, color = _make_bar(ratio)
    pct = ratio * 100

    console.print()
    console.print("  [bold]Context Window Usage[/bold]")
    console.print()
    console.print(f"  [{color}]{bar}[/{color}]  [bold]{pct:.1f}%[/bold]")
    console.print(f"  [dim]{used:,} / {limit:,} tokens used[/dim]")
    console.print()

    # Thresholds
    warn_tok = round(COMPACT_WARNING_THRESHOLD * limit)
    auto_tok = round(COMPACT_AUTO_THRESHOLD * limit)
    console.print(
        f"  [dim]Warning at {COMPACT_WARNING_THRESHOLD:.0%} ({warn_tok:,}) · "
        f"Auto-compact at {COMPACT_AUTO_THRESHOLD:.0%} ({auto_tok:,})[/dim]"
    )

    if used == 0:
        console.print()
        console.print("  [dim](No tokens measured yet — run a turn first.)[/dim]")

    console.print()
