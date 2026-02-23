# 01 — Architecture Overview

A high-level map of the codebase: what every file does, how the layers fit
together, and the path a single user message takes from terminal to API and back.

---

## File Map

```
agentcli/
├── cli.py              Entry point: argument parsing, REPL loop, event rendering
├── agent.py            Core agent loop: streaming, tool execution, preflight pipeline
├── compact.py          Conversation summarisation (auto-compact + /compact)
├── config.py           Config dataclass + git detection
├── cost.py             Token and dollar tracking per turn and session
├── memory.py           AGENT.md loader (user → git-root → cwd hierarchy)
├── permissions.py      Layered tool permission checks + interactive prompts
├── system_prompt.py    Full behavioural system prompt with cache_control blocks
│
├── tools/
│   ├── __init__.py     Tool registry: TOOLS list + TOOL_HANDLERS dict
│   ├── base.py         ToolResult dataclass (output, is_error)
│   ├── bash_tool.py    Shell execution, background tasks, drain_background_tasks()
│   ├── read.py         Multi-format file reader (text, images, PDFs, notebooks)
│   ├── write.py        Atomic file write with parent-dir creation
│   ├── edit.py         Exact-string replacement with uniqueness enforcement
│   ├── glob_tool.py    .gitignore-aware file pattern matching
│   ├── grep_tool.py    Ripgrep-backed content search with Python fallback
│   ├── web_fetch.py    URL fetcher with HTML→Markdown + 15-min cache
│   ├── web_search.py   Web search (Brave API → DuckDuckGo fallback)
│   ├── notebook_edit.py Jupyter cell editor (replace / insert / delete)
│   ├── task_manager.py  Persistent task list (.agentcli/tasks.json)
│   ├── task_agent.py    Subagent spawner with isolated tool-use loop
│   ├── task_output.py   Poll background subagent results
│   └── skill_tool.py   Markdown-based skill loader (.agentcli/skills/)
│
├── commands/
│   ├── __init__.py     Slash-command dispatcher
│   ├── help_cmd.py     /help
│   ├── model_cmd.py    /model [name]
│   ├── clear_cmd.py    /clear
│   ├── compact_cmd.py  /compact
│   ├── cost_cmd.py     /cost
│   └── init_cmd.py     /init (creates AGENT.md template)
│
└── ui/
    ├── theme.py        Rich console + colour palette
    ├── banner.py       Startup banner
    ├── render.py       StreamRenderer: spinner, thinking, text, tool display
    └── input.py        prompt_toolkit session with command completion
```

---

## Execution Flow

```
User types a message
        │
        ▼
  cli.py: REPL loop
        │  check for /slash-command → commands/__init__.py → cmd handler
        │  otherwise:
        ▼
  agent.py: run_turn(user_message)
        │
        ├─ [1] append user message to self.messages
        ├─ [2] check context ratio → auto-compact if ≥ 90 %
        │
        └─ while not interrupted:
               │
               ├─ _preflight()
               │     ├─ _microcompact()          ← trim old tool results in-place
               │     └─ _drain_background_notifications()  ← inject async results
               │
               ├─ _stream_response()
               │     └─ client.messages.stream(...)
               │           yields AgentEvent objects to cli.py renderer
               │
               ├─ collect tool_use blocks from last assistant message
               │
               ├─ for each tool:
               │     ├─ check_permission()       ← permissions.py
               │     ├─ resolve paths
               │     ├─ TOOL_HANDLERS[name](**input)
               │     └─ yield tool_result event
               │
               └─ append tool_results → loop back to _preflight
                         │
                   (no more tools → break)
        │
        ▼
  cli.py: render final cost line
```

---

## Key Data Structures

**`Agent.messages`** — the full conversation history sent to the API on every
call. Format follows the Anthropic messages API: alternating `role: user` and
`role: assistant` dicts, where content is either a string or a list of typed
blocks (`text`, `tool_use`, `tool_result`, `thinking`).

**`AgentEvent`** — a simple dataclass (`type: str`, `data: Any`) yielded by
`run_turn()`. The CLI renders each event type differently (spinner, streaming
text, tool display, warnings). The agent loop and the UI are fully decoupled
through this event stream.

**`ToolResult`** — a two-field dataclass (`output: str`, `is_error: bool`)
returned by every tool handler. The agent wraps it into a `tool_result` block
before appending to `messages`.

**`Config`** — a dataclass holding `model`, `api_key`, `cwd`, `git` (a
`GitInfo` snapshot), `max_tokens`, and `thinking_budget`. Created once at
startup and passed to the Agent; never mutated during a session except by
`/model`.
