"""bash tool - command execution with timeout, background tasks, and cwd support."""

import subprocess
import threading
import os
import signal
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "bash",
    "description": (
        "Execute a bash command and return stdout/stderr. "
        "Default timeout is 120 seconds (max 600). "
        "Use for git, package managers, build tools, tests, and other shell operations. "
        "Do NOT use for file operations that have dedicated tools (read_file, edit_file, etc.). "
        "Always quote paths with spaces. "
        "Use run_in_background=true for long-running processes."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The bash command to execute.",
            },
            "timeout": {
                "type": "integer",
                "description": "Timeout in seconds (default: 120, max: 600).",
                "default": 120,
            },
            "cwd": {
                "type": "string",
                "description": "Working directory for the command. Optional.",
            },
            "description": {
                "type": "string",
                "description": "Brief description of what the command does.",
            },
            "run_in_background": {
                "type": "boolean",
                "description": "Run command in background. Returns immediately with task ID.",
                "default": False,
            },
        },
        "required": ["command"],
    },
}

# Working directory override
_cwd_override: str | None = None

# Background task tracking
_background_tasks: dict[str, dict] = {}
_task_counter = 0
_task_lock = threading.Lock()


def set_cwd(path: str):
    """Set the working directory for bash commands."""
    global _cwd_override
    _cwd_override = path


def drain_background_tasks() -> str:
    """Collect results from all completed background tasks and remove them from state.

    Called as a preflight step before each API call so the model learns about
    finished background work without blocking the main loop.

    Returns a notification string, or "" if nothing has completed.
    """
    notifications: list[str] = []
    completed_ids: list[str] = []

    with _task_lock:
        for task_id, task in _background_tasks.items():
            status = task["status"]
            if status not in ("completed", "timed_out", "error"):
                continue

            completed_ids.append(task_id)
            cmd = task["command"]

            if status == "completed":
                stdout = task.get("stdout", "").strip()
                stderr = task.get("stderr", "").strip()
                rc = task.get("returncode", 0)
                parts = [f"Background task {task_id} completed\nCommand: {cmd}"]
                if stdout:
                    parts.append(f"Output:\n{stdout[:2000]}")
                if stderr:
                    parts.append(f"Stderr:\n{stderr[:500]}")
                if rc != 0:
                    parts.append(f"Exit code: {rc}")
                notifications.append("\n".join(parts))
            elif status == "timed_out":
                notifications.append(
                    f"Background task {task_id} timed out\nCommand: {cmd}"
                )
            else:
                err = task.get("error", "unknown error")
                notifications.append(
                    f"Background task {task_id} failed\nCommand: {cmd}\nError: {err}"
                )

        for task_id in completed_ids:
            del _background_tasks[task_id]

    return "\n\n".join(notifications)


def _run_background(task_id: str, command: str, work_dir: str, timeout: int):
    """Run a command in a background thread."""
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True,
            timeout=timeout, cwd=work_dir,
            env={**os.environ, "TERM": "dumb"},
        )
        with _task_lock:
            _background_tasks[task_id]["status"] = "completed"
            _background_tasks[task_id]["stdout"] = result.stdout
            _background_tasks[task_id]["stderr"] = result.stderr
            _background_tasks[task_id]["returncode"] = result.returncode
    except subprocess.TimeoutExpired:
        with _task_lock:
            _background_tasks[task_id]["status"] = "timed_out"
    except Exception as e:
        with _task_lock:
            _background_tasks[task_id]["status"] = "error"
            _background_tasks[task_id]["error"] = str(e)


def handle(command: str, timeout: int = 120, cwd: str | None = None,
           description: str = "", run_in_background: bool = False,
           **kwargs) -> ToolResult:
    global _task_counter

    timeout = min(timeout, 600)
    work_dir = cwd or _cwd_override or os.getcwd()

    # Background execution
    if run_in_background:
        with _task_lock:
            _task_counter += 1
            task_id = f"bg_{_task_counter}"
            _background_tasks[task_id] = {
                "command": command,
                "status": "running",
                "stdout": "",
                "stderr": "",
            }

        thread = threading.Thread(
            target=_run_background,
            args=(task_id, command, work_dir, timeout),
            daemon=True,
        )
        thread.start()
        return ToolResult(f"Background task started: {task_id}\nCommand: {command}")

    # Foreground execution
    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=work_dir,
            env={**os.environ, "TERM": "dumb"},
        )

        output = ""
        if result.stdout:
            output += result.stdout
        if result.stderr:
            if output:
                output += "\n"
            output += f"[stderr]\n{result.stderr}"
        if result.returncode != 0:
            output += f"\n[exit code: {result.returncode}]"

        # Truncate very long output
        if len(output) > 30000:
            output = output[:15000] + "\n\n... (output truncated, showing first and last 15000 chars) ...\n\n" + output[-15000:]

        return ToolResult(output.strip() or "(no output)")

    except subprocess.TimeoutExpired:
        return ToolResult(
            f"Error: command timed out after {timeout}s. "
            "Consider using run_in_background=true for long-running commands.",
            is_error=True,
        )
    except Exception as e:
        return ToolResult(f"Error running command: {e}", is_error=True)
