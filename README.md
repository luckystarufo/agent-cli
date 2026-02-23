# Agent CLI (Python)

An open-source agentic AI coding assistant that runs in your terminal. It streams responses, executes tools on your local machine, enforces a permission system for write operations, and renders rich markdown output.

## Setup

### Prerequisites

- Python 3.11+
- An [Anthropic API key](https://console.anthropic.com/settings/keys), **or** a locally hosted model via [vLLM](https://github.com/vllm-project/vllm)

### Install

```bash
# Clone and enter the repo
git clone <repo-url> && cd agent-cli

# Create a virtual environment and install
python -m venv venv
source venv/bin/activate
pip install -e .
```

This installs the `agent-cli` command via the `[project.scripts]` entry in `pyproject.toml`.

### Anthropic API Key

Copy the provided template and fill in your key:

```bash
cp .env.example .env
# then edit .env and set ANTHROPIC_API_KEY
```

The CLI automatically loads `.env` from the current working directory on startup. No `export` needed.

Alternatively, pass the key directly:

```bash
agent-cli --api-key "sk-ant-..."
```

For web search, optionally add `BRAVE_SEARCH_API_KEY` to your `.env` (falls back to DuckDuckGo without it).

### Local Model via vLLM

To use a locally hosted model instead of the Anthropic API, point the CLI at your vLLM server:

```bash
# .env
VLLM_BASE_URL="https://<host>:<port>/v1"
VLLM_MODEL="<model-id>"          # e.g. qwen-coder, Qwen2.5-Coder-32B-Instruct-AWQ
```

Or pass flags directly:

```bash
agent-cli --vllm-url https://<host>:<port>/v1 --model <model-id>
```

No `ANTHROPIC_API_KEY` is required in local mode. Cost tracking reports token counts only (no dollar amounts).

## Usage

### Interactive REPL

```bash
agent-cli
```

Launches an interactive session with:
- Streaming markdown output via Rich
- Extended thinking (visible as collapsed reasoning panels)
- Tool execution with permission prompts for write operations
- Prompt history (persisted in `~/.agentcli/history`)
- Slash commands (type `/help` to see them)
- Multiline input (Escape+Enter for newline, Enter to submit)

### One-Shot Mode

```bash
agent-cli -p "Explain what this project does"
```

Runs a single prompt non-interactively and exits. Useful for scripting.

### CLI Options

```
agent-cli [OPTIONS]

  -m, --model MODEL              Model to use (default: claude-sonnet-4-6)
  -k, --api-key KEY              Anthropic API key
  -d, --cwd DIR                  Working directory (default: current directory)
  -p, --prompt TEXT              One-shot prompt (non-interactive)
  -t, --thinking-budget TOKENS   Extended thinking budget (default: 10000)
      --vllm-url URL             vLLM server base URL (enables local model mode)
```

### Examples

```bash
# Use a specific model
agent-cli -m claude-sonnet-4-6

# Work in a different directory
agent-cli -d /path/to/my/project

# One-shot: run tests and fix failures
agent-cli -p "Run the test suite and fix any failing tests"

# One-shot: explain a file
agent-cli -p "Read src/auth.py and explain the authentication flow"

# Use a local vLLM-hosted model
agent-cli --vllm-url https://myserver:4000/v1 --model qwen-coder

# Local model via .env (no flags needed if VLLM_BASE_URL and VLLM_MODEL are set)
agent-cli
```

### Slash Commands

| Command          | Description                                        |
|------------------|----------------------------------------------------|
| `/help`          | Show available commands                            |
| `/clear`         | Clear conversation history                         |
| `/compact`       | Summarize conversation to reclaim context window   |
| `/model [name]`  | Show or switch the current model                   |
| `/cost`          | Show detailed token usage and cost breakdown       |
| `/init`          | Create an `AGENT.md` file in the current directory |
| `/tasks`         | List current session tasks                         |

### Permission System

Tools are divided into **read-only** (always allowed) and **write** (require approval):

- **Always allowed**: `read_file`, `glob`, `grep`, `web_fetch`, `web_search`
- **Requires permission**: `write_file`, `edit_file`, `bash`, `notebook_edit`

When a write tool is invoked, you'll see a prompt:

```
⚡ Run: npm install
Allow? [y]es / [n]o / [a]lways this tool / allow this [p]ath pattern:
```

- `y` — allow this one time
- `n` — deny (tool returns "Permission denied" to the model)
- `a` — allow all future uses of this tool for the session
- `p` — allow all future uses matching this file path / command

Persistent allow rules can be defined in `~/.agentcli/settings.json`:

```json
{
  "permissions": {
    "allow": [
      {"tool": "bash", "path_pattern": "^(git |npm |pytest).*"},
      {"tool": "write_file", "path_pattern": "/home/user/projects/.*"}
    ]
  }
}
```

## Tools

| Tool            | Description                                                              |
|-----------------|--------------------------------------------------------------------------|
| `read_file`     | Read files with line numbers, offset/limit. Handles images, PDFs, notebooks. |
| `write_file`    | Create or overwrite files. Enforces read-before-write on existing files. |
| `edit_file`     | Exact string replacement with uniqueness checks and `replace_all`.       |
| `bash`          | Execute shell commands (120s default timeout, background mode available). |
| `glob`          | File pattern matching, sorted by mtime, `.gitignore`-aware.             |
| `grep`          | Content search (uses ripgrep if available). Multiline, type filters, context. |
| `web_fetch`     | Fetch URL → markdown. 15-minute cache. Auto-upgrades HTTP to HTTPS.      |
| `web_search`    | Web search via Brave Search API or DuckDuckGo fallback.                  |
| `notebook_edit` | Edit Jupyter notebook cells (replace, insert, delete).                   |
| `task_create`   | Create a tracked task with subject, description, and status.            |
| `task_update`   | Update task status, owner, or dependency links.                         |
| `task_get`      | Get full details of a task by ID.                                        |
| `task_list`     | List all tasks grouped by status.                                        |
| `task`          | Spawn a specialized subagent (bash / Explore / Plan / general-purpose). |
| `skill`         | Load and execute a markdown-based skill from `.agentcli/skills/`.       |
| `task_output`   | Retrieve output from a background bash task.                            |

## Architecture

### Package Structure

```
agentcli/
  __init__.py              # Version
  __main__.py              # python -m agentcli entry
  cli.py                   # Arg parsing, REPL loop, slash command dispatch, .env loading
  agent.py                 # Streaming agent loop, yields AgentEvent
  config.py                # Settings, model defaults, git repo detection
  system_prompt.py         # Full system prompt (~2800 tokens of behavioral specification)
  permissions.py           # Tool permission middleware (per-tool, per-path, settings.json)
  cost.py                  # Token/cost tracking (cache-aware pricing per model)
  memory.py                # AGENT.md loading (user-level + project-level)
  compact.py               # Conversation summarization for context management
  ui/
    theme.py               # Rich Console, shared theme/styles
    render.py              # StreamRenderer: Rich Live markdown, thinking panels, spinner
    input.py               # prompt_toolkit session (history, multiline, completions)
    banner.py              # Welcome screen (model, cwd, git branch)
  tools/
    __init__.py            # Tool registry: TOOLS list + TOOL_HANDLERS dict
    base.py                # ToolResult dataclass
    read.py                # read_file
    write.py               # write_file
    edit.py                # edit_file
    bash_tool.py           # bash (foreground + background + drain)
    glob_tool.py           # glob
    grep_tool.py           # grep
    web_fetch.py           # web_fetch
    web_search.py          # web_search
    notebook_edit.py       # notebook_edit
    task_manager.py        # task_create / task_update / task_get / task_list
    task_agent.py          # task (subagent spawning)
    skill_tool.py          # skill (markdown skill loader)
    task_output.py         # task_output (background task polling)
  commands/
    __init__.py            # Slash command registry + dispatcher
    help_cmd.py            # /help
    clear_cmd.py           # /clear
    compact_cmd.py         # /compact
    model_cmd.py           # /model
    cost_cmd.py            # /cost
    init_cmd.py            # /init (creates AGENT.md template)
    tasks_cmd.py           # /tasks
```

### Core Design Patterns

See the [`docs/`](./docs/README.md) directory for detailed writeups of every pattern.

#### 1. Generator-Based Streaming (Event Architecture)

`Agent.run_turn(user_message)` is a Python generator that yields `AgentEvent` objects as the API streams tokens. The CLI consumes these and dispatches to `StreamRenderer` — agent logic and UI are fully decoupled.

#### 2. Tool Co-Location (Schema + Handler Per File)

Each tool exports `TOOL_DEF` (JSON schema for the model) and `handle(**kwargs) -> ToolResult`. The registry collects these into `TOOLS` and `TOOL_HANDLERS`. Adding a tool = one file + two import lines.

#### 3. Permission as Middleware

Every write/exec tool call goes through `check_permission()` before the handler runs. Read-only tools always pass. Write tools prompt interactively, with session-level and persistent `~/.agentcli/settings.json` overrides.

#### 4. Preflight Pipeline (Context Management)

Before every API call: (1) `_microcompact()` trims bloated old tool results in-place, (2) `_drain_background_notifications()` surfaces completed background bash tasks. At 90% context usage, the full conversation is summarized via a separate API call.

#### 5. Subagent Pattern

The `task` tool spins up an isolated agent loop with a role-appropriate tool subset. The parent delegates a sub-problem and receives the final text — keeping parent context clean during bulk exploration or parallel work.

#### 6. Skill System

Skills are markdown files in `.agentcli/skills/` (project) or `~/.agentcli/skills/` (user). The `skill` tool loads them on-demand, strips YAML frontmatter, injects `$ARGUMENTS`, and returns the content as instructions to follow.

#### 7. Task Management

`task_create/update/get/list` tools provide a persistent task list stored in `.agentcli/tasks.json`. Supports status transitions, ownership, and dependency (`blockedBy`/`blocks`) relationships. `/tasks` shows the list in the REPL.

### Data Flow

```
User Input
    │
    ▼
cli.py ──────────── slash command? ──→ commands/*.py
    │
    │ (regular prompt)
    ▼
agent.run_turn(msg)
    │
    ├─→ _preflight(): microcompact + drain background notifications
    ├─→ build_system_prompt() ──→ [cached content blocks]
    │
    ├─→ Anthropic: client.messages.stream() ──→ Anthropic API        ─┐
    ├─→ Local:     openai_client.chat.completions.create(stream=True) ─┤ yield AgentEvent → cli.py → StreamRenderer → terminal
    │
    ├─→ tool_use block? ──→ check_permission() ──→ handler() ──→ ToolResult
    │       └── append tool_result → loop back to stream()
    │
    └─→ end_turn ──→ yield AgentEvent("done")
```

### Dependencies

| Package          | Purpose                                          |
|------------------|--------------------------------------------------|
| `anthropic`      | Anthropic API client with streaming support      |
| `openai`         | OpenAI-compatible client for vLLM local backends |
| `rich`           | Terminal markdown rendering, Live displays       |
| `prompt_toolkit` | Input handling with history and completion       |
| `httpx`          | HTTP client for web_fetch, web_search, and vLLM  |
| `beautifulsoup4` | HTML parsing for web_fetch                       |
| `markdownify`    | HTML → markdown conversion for web_fetch         |
| `pathspec`       | .gitignore pattern matching for glob             |

## AGENT.md

The system loads project-specific instructions from `AGENT.md` files:

1. `~/.agentcli/AGENT.md` — user-level (applies to all projects)
2. `<git-root>/AGENT.md` — project-level
3. `<cwd>/AGENT.md` — directory-level (if different from git root)

These are appended to the system prompt on every session. Use `/init` to generate a template in the current directory.

## Skills

Drop `.md` files into `.agentcli/skills/` to add reusable workflows:

```bash
mkdir -p .agentcli/skills
cat > .agentcli/skills/commit.md << 'EOF'
Review staged changes with `git diff --staged`, write a concise conventional
commit message, and run `git commit`. Scope: $ARGUMENTS
EOF
```

Then during a session just ask: *"Use the commit skill for the auth module"* and the agent will load and follow the skill instructions.
