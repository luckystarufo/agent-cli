# 09 — Task Management Pattern

The task management system gives the model a persistent, structured way to
track work across a multi-step session. Four tools (`task_create`,
`task_update`, `task_get`, `task_list`) mirror what a human developer would
use a todo list for, but the model drives them.

---

## Why

Long agentic runs involve dozens of steps. Without a task list, the model has
to re-derive "what's left to do" from raw conversation history, which wastes
tokens and introduces errors. A task list externalises progress tracking from
the context window.

---

## Storage

Tasks are stored in `.agentcli/tasks.json` under the project working directory.
The file is read once at agent startup (`init_task_manager(cwd)`) and written
on every create/update. Format:

```json
{
  "counter": 3,
  "tasks": {
    "1": {
      "id": "1",
      "subject": "Fix auth bug",
      "description": "The JWT verification fails on expiry edge case.",
      "activeForm": "Fixing auth bug",
      "status": "in_progress",
      "owner": "agent-1",
      "blockedBy": [],
      "blocks": ["2"],
      "created_at": 1709000000.0,
      "updated_at": 1709000010.0
    }
  }
}
```

---

## The Four Tools

### `task_create`

Creates a task in `pending` state. Returns the assigned numeric ID.

```python
task_create(
    subject="Refactor database layer",
    description="Extract raw SQL into repository classes, add unit tests.",
    activeForm="Refactoring database layer",   # optional
)
# → "Task created.\n\nID: 4\nSubject: ..."
```

### `task_update`

Transitions status, changes metadata, or establishes dependency links.

```python
task_update(taskId="4", status="in_progress", owner="agent-main")
task_update(taskId="4", status="completed")
task_update(taskId="4", status="deleted")   # removes the task
task_update(taskId="4", addBlockedBy=["3"]) # task 4 cannot start until 3 is done
task_update(taskId="4", addBlocks=["5"])    # task 5 depends on 4
```

Valid statuses: `pending` → `in_progress` → `completed` (or `deleted`).

### `task_get`

Retrieves full details of one task by ID.

```python
task_get(taskId="4")
# → "ID: 4\nSubject: ...\nStatus: in_progress\nOwner: agent-main\n..."
```

### `task_list`

Lists all non-deleted tasks grouped by status (`IN PROGRESS` first, then
`PENDING`, then `COMPLETED`). Each line shows ID, subject, owner, and any
blocking dependencies at a glance.

```
=== IN PROGRESS ===
  [4] Refactor database layer (agent-main)
=== PENDING ===
  [5] Add integration tests [blocked by: 4]
=== COMPLETED ===
  [3] Set up CI pipeline
```

---

## Thread Safety

All reads and writes go through `_lock: threading.Lock()`. This matters because
`task_agent.py` subagents may read/write the shared task store concurrently
with the parent agent. The JSON file write is also guarded by the lock.

---

## REPL Command

`/tasks` calls `task_list_handle()` directly and prints to the terminal,
letting the user inspect task state at any time without sending a message.

---

## Implementation Reference

| Concern | Location |
|---|---|
| Task CRUD logic | `agentcli/tools/task_manager.py` |
| Initialisation | `Agent.__init__` → `init_task_manager(config.cwd)` |
| REPL command | `agentcli/commands/tasks_cmd.py` |
| Registration | `agentcli/tools/__init__.py` |
