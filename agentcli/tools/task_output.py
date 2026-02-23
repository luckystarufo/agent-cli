"""TaskOutput tool - retrieve output from a background bash task.

Implements the same pattern as's TaskOutput tool (s08).
Polls the background task registry maintained by bash_tool.
"""

import time

from agentcli.tools.base import ToolResult


TASK_OUTPUT_DEF = {
    "name": "task_output",
    "description": (
        "Get the output from a background bash task started with run_in_background=true. "
        "Use block=true (default) to wait for completion, or block=false to check status immediately."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "task_id": {
                "type": "string",
                "description": "The task ID returned when the background task was started (e.g. 'bg_1').",
            },
            "block": {
                "type": "boolean",
                "description": "Wait for task completion before returning. Default: true.",
                "default": True,
            },
            "timeout": {
                "type": "integer",
                "description": "Max wait time in milliseconds when block=true. Default: 30000.",
                "default": 30000,
            },
        },
        "required": ["task_id"],
    },
}


def handle(task_id: str, block: bool = True, timeout: int = 30000, **kwargs) -> ToolResult:
    # Import lazily to avoid circular imports at module load
    from agentcli.tools.bash_tool import _background_tasks, _task_lock

    deadline = time.monotonic() + timeout / 1000.0

    while True:
        with _task_lock:
            task = _background_tasks.get(task_id)

        if task is None:
            return ToolResult(f"Task '{task_id}' not found.", is_error=True)

        status = task.get("status", "unknown")

        if status == "running" and block and time.monotonic() < deadline:
            time.sleep(0.25)
            continue

        # Build output report
        lines = [
            f"Task ID: {task_id}",
            f"Status:  {status}",
            f"Command: {task.get('command', '')}",
        ]

        stdout = task.get("stdout", "")
        stderr = task.get("stderr", "")

        if stdout:
            lines.append(f"\n--- stdout ---\n{stdout.rstrip()}")
        if stderr:
            lines.append(f"\n--- stderr ---\n{stderr.rstrip()}")
        if "returncode" in task:
            lines.append(f"\nExit code: {task['returncode']}")
        if status == "timed_out":
            lines.append("\n[Task timed out]")
        if status == "error":
            lines.append(f"\nError: {task.get('error', 'unknown')}")
        if status == "running":
            lines.append("\n[Task still running — timed out waiting]")

        return ToolResult("\n".join(lines))
