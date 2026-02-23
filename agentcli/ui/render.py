"""Rich-based streaming markdown, tool display, thinking panels, and live spinner."""

import time
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text
from rich.live import Live
from rich.spinner import Spinner
from rich.columns import Columns
from rich.table import Table
from agentcli.ui.theme import console


class StreamRenderer:
    """Renders streaming agent events using Rich.

    Handles:
    - Streaming markdown text via Rich Live (re-renders on each delta)
    - Thinking panels (dimmed, collapsed)
    - Tool call/result display
    - Live spinner during generation
    - Cost display
    - Graceful cleanup on interruption
    """

    def __init__(self):
        self._text_buffer = ""
        self._thinking_buffer = ""
        self._live: Live | None = None
        self._in_thinking = False
        self._spinner_live: Live | None = None
        self._token_count = 0

    # ── Spinner (shown while waiting for first token) ──

    def start_spinner(self):
        """Show a spinner while waiting for the API response."""
        self._spinner_live = Live(
            Spinner("dots", text="[dim] Thinking...[/dim]"),
            console=console,
            refresh_per_second=10,
        )
        self._spinner_live.start()

    def stop_spinner(self):
        """Stop the waiting spinner."""
        if self._spinner_live:
            try:
                self._spinner_live.stop()
            except Exception:
                pass
            self._spinner_live = None

    # ── Text streaming ──

    def start_text(self):
        """Begin a new text streaming block."""
        self.stop_spinner()
        self._text_buffer = ""
        self._live = Live(
            Markdown("▌"),
            console=console,
            refresh_per_second=12,
            vertical_overflow="visible",
        )
        self._live.start()

    def add_text_delta(self, delta: str):
        """Add a text delta and re-render markdown."""
        self._text_buffer += delta
        if self._live:
            try:
                self._live.update(Markdown(self._text_buffer + "▌"))
            except Exception:
                pass

    def stop_text(self):
        """End the text streaming block."""
        if self._live:
            try:
                # Final render without cursor
                self._live.update(Markdown(self._text_buffer))
                self._live.stop()
            except Exception:
                pass
            self._live = None

    # ── Thinking ──

    def start_thinking(self):
        """Begin a thinking block."""
        self.stop_spinner()
        self._thinking_buffer = ""
        self._in_thinking = True
        self._live = Live(
            Spinner("dots", text="[dim italic] thinking...[/dim italic]"),
            console=console,
            refresh_per_second=4,
        )
        self._live.start()

    def add_thinking_delta(self, delta: str):
        """Add a thinking delta."""
        self._thinking_buffer += delta
        if self._live:
            lines = self._thinking_buffer.strip().split("\n")
            # Show abbreviated thinking
            if len(lines) <= 4:
                preview = "\n".join(lines)
            else:
                preview = "\n".join(lines[:2]) + f"\n... ({len(lines)} lines)" + "\n" + lines[-1]
            try:
                self._live.update(
                    Panel(
                        Text(preview, style="dim italic"),
                        title="[dim]thinking[/dim]",
                        border_style="dim",
                        expand=False,
                        padding=(0, 1),
                    )
                )
            except Exception:
                pass

    def stop_thinking(self):
        """End the thinking block."""
        if self._live:
            try:
                if self._thinking_buffer.strip():
                    lines = self._thinking_buffer.strip().split("\n")
                    summary = f"[dim italic]({len(lines)} lines of reasoning)[/dim italic]"
                    self._live.update(Text.from_markup(f"  {summary}"))
                self._live.stop()
            except Exception:
                pass
            self._live = None
        self._in_thinking = False

    # ── Tool calls and results ──

    def show_tool_call(self, name: str, inputs: dict):
        """Display a tool call with its parameters."""
        self.stop_spinner()
        parts = []
        for k, v in inputs.items():
            v_str = str(v)
            if len(v_str) > 100:
                v_str = v_str[:97] + "..."
            parts.append(f"[tool.param]{k}[/tool.param]=[tool.value]{v_str}[/tool.value]")

        params = " ".join(parts)
        console.print(f"\n  [tool.name]⚙ {name}[/tool.name]  {params}")

    def show_tool_result(self, output: str, is_error: bool = False):
        """Display a tool result (truncated preview)."""
        lines = output.split("\n")
        preview = lines[:10]
        style = "red" if is_error else "dim"

        for line in preview:
            truncated = line[:200] + "..." if len(line) > 200 else line
            console.print(f"    [{style}]{truncated}[/{style}]")
        if len(lines) > 10:
            console.print(f"    [dim]... ({len(lines) - 10} more lines)[/dim]")

    def show_permission_denied(self, tool_name: str, message: str):
        """Show that a tool was denied."""
        console.print(f"  [warning]⚠ {tool_name}: {message}[/warning]")

    # ── Status displays ──

    def show_cost(self, cost_str: str):
        """Display cost information after a turn."""
        console.print(f"\n  [cost]{cost_str}[/cost]")

    def show_usage(self, input_tokens: int, output_tokens: int,
                   cache_read: int = 0, cache_creation: int = 0):
        """Show token usage for this turn."""
        parts = [f"[dim]{input_tokens:,} in / {output_tokens:,} out[/dim]"]
        if cache_read:
            parts.append(f"[dim]{cache_read:,} cache read[/dim]")
        if cache_creation:
            parts.append(f"[dim]{cache_creation:,} cache write[/dim]")

    def show_error(self, message: str):
        """Display an error message."""
        console.print(f"\n  [error]✗ {message}[/error]")

    def show_warning(self, message: str):
        """Display a warning message."""
        console.print(f"\n  [warning]⚠ {message}[/warning]")

    def show_interrupted(self):
        """Show interruption message."""
        console.print("\n  [dim]↵ Interrupted[/dim]")

    # ── Cleanup ──

    def cleanup(self):
        """Clean up any active live displays."""
        for live in (self._live, self._spinner_live):
            if live:
                try:
                    live.stop()
                except Exception:
                    pass
        self._live = None
        self._spinner_live = None
