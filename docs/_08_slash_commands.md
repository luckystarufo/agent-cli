# 08 — Slash Command System

Slash commands (`/compact`, `/model`, `/cost`, ...) are the user's escape hatch
to inspect and control agent state outside of a normal conversational turn.
They are dispatched synchronously before the agent loop runs, so they never
consume API tokens.

---

## Dispatch (`commands/__init__.py`)

```python
COMMANDS: dict[str, Callable] = {
    "help":    help_run,
    "model":   model_run,
    "clear":   clear_run,
    "compact": compact_run,
    "cost":    cost_run,
    "init":    init_run,
}

def dispatch(user_input: str, context: dict) -> bool:
    # strip leading '/', split on first space
    name, _, args = user_input[1:].partition(" ")
    handler = COMMANDS.get(name.lower())
    if handler:
        handler(args.strip(), context)
        return True
    return False   # unknown command — let agent handle it
```

`context` is `{"agent": Agent}`, giving command handlers full access to the
agent's state.

---

## Built-In Commands

| command | file | what it does |
|---|---|---|
| `/help` | `help_cmd.py` | print command list |
| `/model [name]` | `model_cmd.py` | show current model or switch to a new one |
| `/clear` | `clear_cmd.py` | `agent.messages.clear()` — fresh context |
| `/compact` | `compact_cmd.py` | manual `summarize_conversation()` with identity re-injection |
| `/cost` | `cost_cmd.py` | print `cost_tracker.format_session()` |
| `/init` | `init_cmd.py` | create `AGENT.md` template in cwd |

---

## Adding a New Command

1. Create `agentcli/commands/my_cmd.py`:

```python
from agentcli.ui.theme import console

def run(args: str, context: dict):
    agent = context["agent"]
    # ... do something with agent state ...
    console.print("  done.")
```

2. Register in `commands/__init__.py`:

```python
from agentcli.commands.my_cmd import run as my_run
COMMANDS["mycommand"] = my_run
```

The REPL's tab-completion (`ui/input.py`) picks up new command names
automatically via `get_command_names()`.

---

## Non-Interactive (One-Shot) Mode

When `--prompt` / `-p` is passed, `cli.py` skips the REPL entirely and runs
a single agent turn:

```python
if args.prompt:
    run_agent_turn(agent, args.prompt, renderer)
    return
```

This enables scripted use:

```bash
agent-cli -p "run the test suite and show failures"
agent-cli -p "summarise the changes in the last 5 commits"
```

Slash commands are not available in one-shot mode (there's no REPL to route
them through), but the full tool loop, permission system, and streaming output
all work normally.
