# 06 — Subagents & Asynchronous Execution

Two mechanisms let the agent push work off the main context: **subagents**
(isolated synchronous tool loops) and **background tasks** (async shell
threads). Together they allow the agent to delegate exploratory work, run
long-lived processes, and integrate results without blocking the user.

---

## Subagents (`task` tool / `task_agent.py`)

A subagent is a fully independent agent loop spun up inside a tool call. It
runs to completion and returns its final text response as a `ToolResult`.

### Agent Types

| type | tools available | system prompt focus |
|---|---|---|
| `bash` | `bash` only | shell command specialist |
| `general-purpose` | all tools | open-ended research and execution |
| `Explore` | read-only tools | codebase search and analysis |
| `Plan` | read-only tools | architecture planning |

### Lifecycle

```python
# tool invocation (inside agent.py tool loop):
result = task_handle(subagent_type="Explore", prompt="Find all API endpoints")

# inside task_agent.py:
messages = [{"role": "user", "content": prompt}]
for _ in range(MAX_TURNS):          # MAX_TURNS = 30
    response = client.messages.create(model=_model, tools=tools, messages=messages)
    # execute tools, append results, loop
    if response.stop_reason == "end_turn":
        return ToolResult(f"[Explore subagent]\n\n{final_text}")
```

The subagent shares the same API key and model as the parent but has a clean,
separate `messages` list — it cannot see the parent's conversation history.
This keeps the parent context lean when doing bulk exploration.

### Why Use Subagents?

- **Context isolation**: exploratory tool calls (grep 50 files, read 20 docs)
  don't pollute the main conversation history.
- **Specialisation**: the subagent gets a focused system prompt tuned to its
  role rather than the full behavioural specification.
- **Composability**: the parent delegates a whole sub-problem and gets back a
  single clean answer.

---

## Background Shell Tasks (`bash` tool + `bash_tool.py`)

Any `bash` call with `run_in_background=true` is handed to a daemon thread:

```python
# Model calls:  bash(command="npm run build", run_in_background=True)
# Returns immediately:
ToolResult("Background task started: bg_1\nCommand: npm run build")
```

Internally, `_run_background()` writes results into `_background_tasks[task_id]`
once the subprocess finishes.

### Background Task State

```python
_background_tasks: dict[str, dict] = {
    "bg_1": {
        "command": "npm run build",
        "status": "running" | "completed" | "timed_out" | "error",
        "stdout": "...",
        "stderr": "...",
        "returncode": 0,
    }
}
```

### Drain Pattern (Preflight Step)

Results are surfaced on the next turn via `_drain_background_notifications()`,
called as part of `_preflight()` before every API call:

```python
def drain_background_tasks() -> str:
    # Atomically collect all completed/failed/timed-out tasks
    # Delete them from _background_tasks (one-shot delivery)
    # Return formatted notification string
```

If anything completed, the notification is appended as a `role: user` message:

```
[Background tasks completed]

Background task bg_1 completed
Command: npm run build
Output:
... up to 2000 chars of stdout ...
Exit code: 0
```

The model sees this at the start of the next tool loop iteration and can react:
report results, inspect the output, or kick off follow-up tasks.

### Self-Evolution Use Case

The background task + drain combination enables a self-directed workflow:

```
1. Model runs tests in background  →  bg_1 (pytest)
2. Model continues reading code    →  no blocking
3. Next API call: drain fires      →  model sees test failures
4. Model fixes the failing test    →  guided by the actual failure output
5. Model runs tests again          →  bg_2 (pytest, second run)
```

Without draining, step 3 never happens — the model would never learn the
tests failed.

---

## Persistent Task List (`task_manager.py`)

The `task_create / task_update / task_get / task_list` tools give the model a
simple durable task registry stored in `.agentcli/tasks.json`:

```json
[
  { "id": "1", "subject": "Fix login bug", "status": "in_progress", ... },
  { "id": "2", "subject": "Write tests", "status": "pending", ... }
]
```

This is not for async execution — it's a structured scratchpad the model uses
to track multi-step plans across multiple turns, survive `/compact` events, and
communicate intent to the human user via `/tasks` display.
