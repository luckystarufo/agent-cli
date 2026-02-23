"""prompt_toolkit session with history, multiline, and completions."""

from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.styles import Style


# Completion menu style — dark theme matching the rest of the UI
_COMPLETION_STYLE = Style.from_dict({
    "completion-menu.completion":                "bg:#1e1e2e #cdd6f4",
    "completion-menu.completion.current":        "bg:#313244 #cdd6f4 bold",
    "completion-menu.meta.completion":           "bg:#1e1e2e #585b70",
    "completion-menu.meta.completion.current":   "bg:#313244 #a6adc8",
})


class SlashCompleter(Completer):
    """Completer that only activates for slash commands.

    specs: {cmd: (description, {sub_arg: sub_description} | None)}
    Example:
        {"/model": ("Switch AI model", {"claude-sonnet-4-6": "Recommended", ...}),
         "/help":  ("Show help", None), ...}
    """

    def __init__(self, specs: dict[str, tuple[str, dict[str, str] | None]]):
        self.specs = specs

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor

        # Only complete when the line starts with /
        if not text.startswith("/"):
            return

        words = text.split()
        if not words:
            return

        # ── Phase 1: completing the command name ────────────────────────────
        if len(words) == 1 and not text.endswith(" "):
            partial = words[0]
            for cmd, (desc, _) in sorted(self.specs.items()):
                if cmd.startswith(partial):
                    yield Completion(
                        cmd,
                        start_position=-len(partial),
                        display_meta=desc,
                    )
            return

        # ── Phase 2: completing sub-arguments (e.g. model names) ───────────
        cmd = words[0]
        spec = self.specs.get(cmd)
        if spec is None:
            return

        _, sub_args = spec
        if not sub_args:
            return

        # partial = whatever the user has typed so far for the sub-argument
        partial = "" if text.endswith(" ") or len(words) <= 1 else words[-1]
        for arg, desc in sub_args.items():
            if arg.startswith(partial):
                yield Completion(
                    arg,
                    start_position=-len(partial),
                    display_meta=desc,
                )


def create_session(
    command_specs: dict[str, tuple[str, dict[str, str] | None]],
) -> PromptSession:
    """Create a prompt_toolkit session with history and slash-command completion."""
    history_dir = Path.home() / ".agentcli"
    history_dir.mkdir(exist_ok=True)
    history_file = history_dir / "history"

    # Key bindings: Escape+Enter inserts a newline (Enter alone submits)
    bindings = KeyBindings()

    @bindings.add(Keys.Escape, Keys.Enter)
    def _(event):
        event.current_buffer.insert_text("\n")

    session: PromptSession = PromptSession(
        history=FileHistory(str(history_file)),
        completer=SlashCompleter(command_specs),
        complete_while_typing=True,
        key_bindings=bindings,
        multiline=False,
        style=_COMPLETION_STYLE,
    )

    return session


def get_input(session: PromptSession) -> str | None:
    """Get user input. Returns None on EOF/Ctrl-D."""
    try:
        text = session.prompt("› ")
        return text
    except EOFError:
        return None
    except KeyboardInterrupt:
        return ""  # Empty string = skip, not quit
