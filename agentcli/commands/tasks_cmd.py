"""tasks command - list current session tasks."""

from agentcli.ui.theme import console
from agentcli.tools.task_manager import task_list_handle


def run(args: str, context: dict):
    result = task_list_handle()
    if result.is_error:
        console.print(f"[error]{result.output}[/error]")
    else:
        console.print(result.output)
