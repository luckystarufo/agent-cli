"""Slash command registry and dispatcher."""

from agentcli.commands.help_cmd import run as help_run
from agentcli.commands.clear_cmd import run as clear_run
from agentcli.commands.compact_cmd import run as compact_run
from agentcli.commands.model_cmd import run as model_run, KNOWN_MODELS
from agentcli.commands.cost_cmd import run as cost_run
from agentcli.commands.init_cmd import run as init_run
from agentcli.commands.tasks_cmd import run as tasks_run
from agentcli.commands.context_cmd import run as context_run

COMMANDS = {
    "/help": help_run,
    "/clear": clear_run,
    "/compact": compact_run,
    "/model": model_run,
    "/cost": cost_run,
    "/init": init_run,
    "/tasks": tasks_run,
    "/context": context_run,
}

# Completion specs: {cmd: (description, {sub_arg: sub_description} | None)}
COMMAND_SPECS: dict[str, tuple[str, dict[str, str] | None]] = {
    "/help":    ("Show help",                  None),
    "/clear":   ("Clear conversation history", None),
    "/compact": ("Summarize context",          None),
    "/model":   ("Switch AI model",            KNOWN_MODELS),
    "/cost":    ("Show token costs",           None),
    "/init":    ("Initialize project",         None),
    "/tasks":   ("Show task list",             None),
    "/context": ("Show context window usage",  None),
    "/exit":    ("Exit agent-cli",             None),
    "/quit":    ("Exit agent-cli",             None),
}


def dispatch(command_line: str, context: dict) -> bool:
    """Dispatch a slash command. Returns True if handled, False otherwise."""
    parts = command_line.strip().split(maxsplit=1)
    cmd = parts[0].lower()
    args = parts[1] if len(parts) > 1 else ""

    handler = COMMANDS.get(cmd)
    if handler:
        handler(args, context)
        return True
    return False


def get_command_specs() -> dict[str, tuple[str, dict[str, str] | None]]:
    """Return completion specs for all commands."""
    return COMMAND_SPECS
