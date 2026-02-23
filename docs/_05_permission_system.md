# 05 — Permission System

The agent can execute arbitrary shell commands and modify files. The permission
system gates every write/execute action through a layered decision chain so the
user always has control without being constantly interrupted.

---

## Decision Chain

```
check_permission(tool_name, tool_input)
        │
        ▼
[1] Is it a read-only tool?          → ALLOW (no prompt ever)
        │ no
        ▼
[2] Is it session-allowed?           → ALLOW (user said "always" earlier)
        │ no
        ▼
[3] Does it match a session path rule? → ALLOW (user approved this path)
        │ no
        ▼
[4] Does it match a settings.json rule? → ALLOW (persistent user config)
        │ no
        ▼
[5] Prompt the user interactively    → yes / always / path / no
```

Returns `(allowed: bool, message: str)`. On denial, the agent passes the
message back to the model as a `tool_result` with `is_error=True`, so the
model can explain the situation and try an alternative.

---

## Layer 1 — Read-Only Tools

```python
READ_ONLY_TOOLS = {"read_file", "glob", "grep", "web_fetch", "web_search"}
```

These never mutate state. They bypass all further checks.

---

## Layer 2 & 3 — Session State

Two module-level dicts accumulate approvals during a session:

```python
_always_allowed_tools: set[str]                  # whole tools
_always_allowed_paths: dict[str, list[re.Pattern]] # tool → compiled path patterns
```

When the user responds `a` (always) to a prompt, the tool name is added to
`_always_allowed_tools`. When the user responds `p` (path), a compiled
`re.escape(path)` pattern is added to `_always_allowed_paths[tool_name]`.

These are in-memory only — they reset when the process exits.

---

## Layer 4 — Settings File

`~/.agentcli/settings.json` can pre-approve tools and paths persistently:

```json
{
  "permissions": {
    "allow": [
      { "tool": "bash" },
      { "tool": "edit_file", "path_pattern": ".*/my_project/.*" },
      { "tool": "*" }
    ]
  }
}
```

Rules are checked in order. `tool: "*"` matches any tool. If a `path_pattern`
is present, it is matched with `re.match()` against the extracted path from
tool input.

---

## Layer 5 — Interactive Prompt

If all layers pass without a match, the user is shown a one-line summary of
the action and given four options:

```
  ⚡ Run: pytest tests/ -q
  Allow? [y]es / [n]o / [a]lways this tool / allow this [p]ath pattern:
```

- **y / enter** — allow once
- **n** — deny; model receives an error explaining the denial
- **a** — add to `_always_allowed_tools` for this session
- **p** — add this exact path to `_always_allowed_paths` for this session

---

## Path Extraction

Before checking path rules, the system extracts the most relevant path from
tool input using a priority search:

```python
for key in ("file_path", "path", "notebook_path", "cwd"):
    if key in tool_input:
        return str(tool_input[key])
# fallback for bash:
if "command" in tool_input:
    return tool_input["command"]
```

---

## Action Descriptions

The prompt shows a human-readable action summary rather than raw JSON:

| tool | displayed as |
|---|---|
| `bash` | `Run: <command truncated to 120 chars>` |
| `write_file` | `Write path/to/file (N lines)` |
| `edit_file` | `Edit path/to/file` |
| `notebook_edit` | `Notebook replace: path/to/file.ipynb` |
| anything else | `tool_name: <extracted path>` |
