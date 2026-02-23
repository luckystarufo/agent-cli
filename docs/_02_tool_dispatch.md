# 02 — Tool Dispatch Pattern

Every capability the agent can use is expressed as a **tool**: a schema the
model sees plus a Python handler that executes it. This pattern keeps the LLM
interface completely decoupled from implementation and makes adding new tools a
one-file change.

---

## The Three-Part Contract

Each tool lives in its own file under `agentcli/tools/` and must provide
exactly two exports:

```python
# 1. Schema — what the model sees
TOOL_DEF: dict = {
    "name": "edit_file",
    "description": "...",
    "input_schema": {
        "type": "object",
        "properties": { ... },
        "required": [...],
    },
}

# 2. Handler — what Python executes
def handle(**kwargs) -> ToolResult:
    ...
    return ToolResult(output="...", is_error=False)
```

Both are imported and wired together in the central registry:

```python
# agentcli/tools/__init__.py
TOOLS = [READ_DEF, WRITE_DEF, EDIT_DEF, BASH_DEF, ...]   # sent to API
TOOL_HANDLERS = {                                          # used at runtime
    "read_file": read_handle,
    "edit_file": edit_handle,
    "bash":      bash_handle,
    ...
}
```

The agent dispatches in a single line:

```python
handler = TOOL_HANDLERS.get(tool_name)
result = handler(**resolved_input)   # ToolResult
```

---

## ToolResult

```python
# agentcli/tools/base.py
@dataclass
class ToolResult:
    output: str
    is_error: bool = False
```

`is_error=True` sets the `is_error` flag on the `tool_result` block sent back
to the model, telling it that the operation failed. The output string is always
populated with a human-readable explanation of the error.

---

## Read-Only Tool Set

```python
READ_ONLY_TOOLS = {"read_file", "glob", "grep", "web_fetch", "web_search"}
```

Tools in this set bypass the permission system entirely — they can never
destructively modify state, so no prompt is needed. The permission check in
`agent.py` queries this set before doing anything else.

---

## Adding a New Tool

1. Create `agentcli/tools/my_tool.py` with `TOOL_DEF` and `handle()`.
2. Import both in `agentcli/tools/__init__.py`.
3. Add `MY_DEF` to `TOOLS` and `"my_tool": my_handle` to `TOOL_HANDLERS`.
4. If the tool is read-only, add its name to `READ_ONLY_TOOLS`.

That's it. The agent loop, permission system, and UI all pick it up
automatically.

---

## Path Resolution

Before calling a handler, `agent.py` resolves all relative paths against
`config.cwd`:

```python
for key in ("file_path", "path", "directory", "notebook_path", "cwd"):
    if key in resolved_input and isinstance(resolved_input[key], str):
        resolved_input[key] = self._resolve_path(resolved_input[key])
```

This means tool handlers always receive absolute paths and never need to reason
about the working directory themselves.

---

## Read-Before-Edit Enforcement

For `edit_file` and `write_file` (when the target already exists), the agent
checks that the file was read earlier in the session:

```python
if resolved not in self.files_read:
    return ToolResult("Error: You must read {path} before editing it.", is_error=True)
```

`files_read` is populated whenever `read_file` or `grep` (on a specific file)
succeeds. This prevents the model from overwriting files it has never seen.
