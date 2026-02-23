"""Task management tools - task_create, task_update, task_get, task_list.

Implements the same pattern as's TaskCreate/TaskUpdate/TaskGet/TaskList tools.
Tasks are persisted to .agentcli/tasks.json in the project directory.
"""

import json
import time
import threading
from pathlib import Path

from agentcli.tools.base import ToolResult


_lock = threading.Lock()
_tasks: dict[str, dict] = {}
_task_counter = 0
_tasks_file: Path | None = None

VALID_STATUSES = {"pending", "in_progress", "completed", "deleted"}


def init_task_manager(cwd: Path):
    """Load persisted tasks from disk. Called once on agent startup."""
    global _tasks_file, _task_counter
    tasks_dir = cwd / ".agentcli"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    _tasks_file = tasks_dir / "tasks.json"
    if _tasks_file.exists():
        try:
            data = json.loads(_tasks_file.read_text())
            with _lock:
                _tasks.update(data.get("tasks", {}))
                _task_counter = data.get("counter", 0)
        except Exception:
            pass


def _save():
    if _tasks_file:
        try:
            _tasks_file.write_text(json.dumps(
                {"counter": _task_counter, "tasks": _tasks}, indent=2
            ))
        except Exception:
            pass


def _fmt(task: dict) -> str:
    lines = [
        f"ID: {task['id']}",
        f"Subject: {task['subject']}",
        f"Status: {task['status']}",
    ]
    if task.get("description"):
        lines.append(f"Description: {task['description']}")
    if task.get("owner"):
        lines.append(f"Owner: {task['owner']}")
    if task.get("blockedBy"):
        lines.append(f"Blocked by: {', '.join(task['blockedBy'])}")
    if task.get("blocks"):
        lines.append(f"Blocks: {', '.join(task['blocks'])}")
    return "\n".join(lines)


# ── TaskCreate ────────────────────────────────────────────────────────────────

TASK_CREATE_DEF = {
    "name": "task_create",
    "description": (
        "Create a new task to track work items. "
        "Use to capture pending work, in-progress tasks, or completed items. "
        "Returns the new task ID."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "subject": {
                "type": "string",
                "description": "Brief imperative title (e.g. 'Fix authentication bug').",
            },
            "description": {
                "type": "string",
                "description": "Detailed description of what needs to be done.",
            },
            "activeForm": {
                "type": "string",
                "description": "Present-continuous shown while in_progress (e.g. 'Fixing bug').",
            },
        },
        "required": ["subject", "description"],
    },
}


def task_create_handle(subject: str, description: str, activeForm: str = "", **kwargs) -> ToolResult:
    global _task_counter
    with _lock:
        _task_counter += 1
        task_id = str(_task_counter)
        task = {
            "id": task_id,
            "subject": subject,
            "description": description,
            "activeForm": activeForm,
            "status": "pending",
            "owner": "",
            "blockedBy": [],
            "blocks": [],
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        _tasks[task_id] = task
        _save()
    return ToolResult(f"Task created.\n\n{_fmt(task)}")


# ── TaskUpdate ────────────────────────────────────────────────────────────────

TASK_UPDATE_DEF = {
    "name": "task_update",
    "description": (
        "Update a task's status, subject, description, owner, or dependency links. "
        "Set status to 'deleted' to remove a task permanently."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "taskId": {"type": "string", "description": "The task ID to update."},
            "status": {
                "type": "string",
                "enum": ["pending", "in_progress", "completed", "deleted"],
                "description": "New status.",
            },
            "subject": {"type": "string", "description": "New subject."},
            "description": {"type": "string", "description": "New description."},
            "activeForm": {"type": "string"},
            "owner": {"type": "string", "description": "Owner or agent name."},
            "addBlockedBy": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Task IDs that must complete before this one can start.",
            },
            "addBlocks": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Task IDs that this task blocks.",
            },
        },
        "required": ["taskId"],
    },
}


def task_update_handle(
    taskId: str,
    status: str = None,
    subject: str = None,
    description: str = None,
    activeForm: str = None,
    owner: str = None,
    addBlockedBy: list = None,
    addBlocks: list = None,
    **kwargs,
) -> ToolResult:
    with _lock:
        task = _tasks.get(taskId)
        if not task:
            return ToolResult(f"Task {taskId} not found.", is_error=True)

        if status is not None:
            if status not in VALID_STATUSES:
                return ToolResult(
                    f"Invalid status '{status}'. Must be one of: {', '.join(sorted(VALID_STATUSES))}",
                    is_error=True,
                )
            if status == "deleted":
                del _tasks[taskId]
                _save()
                return ToolResult(f"Task {taskId} deleted.")
            task["status"] = status

        if subject is not None:
            task["subject"] = subject
        if description is not None:
            task["description"] = description
        if activeForm is not None:
            task["activeForm"] = activeForm
        if owner is not None:
            task["owner"] = owner
        if addBlockedBy:
            for dep in addBlockedBy:
                if dep not in task["blockedBy"]:
                    task["blockedBy"].append(dep)
        if addBlocks:
            for dep in addBlocks:
                if dep not in task["blocks"]:
                    task["blocks"].append(dep)

        task["updated_at"] = time.time()
        _save()

    return ToolResult(f"Task updated.\n\n{_fmt(task)}")


# ── TaskGet ───────────────────────────────────────────────────────────────────

TASK_GET_DEF = {
    "name": "task_get",
    "description": "Get full details of a specific task by ID.",
    "input_schema": {
        "type": "object",
        "properties": {
            "taskId": {"type": "string", "description": "The task ID to retrieve."},
        },
        "required": ["taskId"],
    },
}


def task_get_handle(taskId: str, **kwargs) -> ToolResult:
    with _lock:
        task = _tasks.get(taskId)
    if not task:
        return ToolResult(f"Task {taskId} not found.", is_error=True)
    return ToolResult(_fmt(task))


# ── TaskList ──────────────────────────────────────────────────────────────────

TASK_LIST_DEF = {
    "name": "task_list",
    "description": (
        "List all tasks grouped by status. "
        "Shows in_progress tasks first, then pending, then completed."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
    },
}


def task_list_handle(**kwargs) -> ToolResult:
    with _lock:
        tasks = list(_tasks.values())

    if not tasks:
        return ToolResult("No tasks.")

    by_status: dict[str, list] = {"in_progress": [], "pending": [], "completed": []}
    for t in tasks:
        bucket = by_status.get(t["status"])
        if bucket is not None:
            bucket.append(t)

    lines = []
    for status in ("in_progress", "pending", "completed"):
        group = by_status[status]
        if not group:
            continue
        label = status.replace("_", " ").upper()
        lines.append(f"=== {label} ===")
        for t in group:
            blocked = f" [blocked by: {', '.join(t['blockedBy'])}]" if t.get("blockedBy") else ""
            owner = f" ({t['owner']})" if t.get("owner") else ""
            lines.append(f"  [{t['id']}] {t['subject']}{owner}{blocked}")

    return ToolResult("\n".join(lines))
