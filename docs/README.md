# Agent CLI — Design Pattern Docs

Ten documents covering every major design pattern in the codebase.
Read them in order for a full mental model, or jump to whichever layer you need.

| # | Document | What you'll learn |
|---|---|---|
| 01 | [Architecture Overview](./_01_overview.md) | File map, execution flow, core data structures |
| 02 | [Tool Dispatch](./_02_tool_dispatch.md) | TOOL_DEF + handle() + TOOL_HANDLERS registry, path resolution, read-before-edit |
| 03 | [Streaming Events](./_03_streaming_events.md) | AgentEvent generator, streaming lifecycle, Ctrl+C handling, CLI rendering |
| 04 | [Context Management](./_04_context_management.md) | Preflight pipeline, microcompact, background drain, auto-compact, identity re-injection |
| 05 | [Permission System](./_05_permission_system.md) | Five-layer decision chain, session state, settings.json rules, interactive prompts |
| 06 | [Subagents & Async](./_06_subagents_and_async.md) | Subagent types, background task threads, drain pattern, persistent task list |
| 07 | [Memory & Config](./_07_memory_and_config.md) | AGENT.md hierarchy, skill system, prompt caching, Config dataclass |
| 08 | [Slash Commands](./_08_slash_commands.md) | Command registry, adding new commands, one-shot mode |
| 09 | [Task Management](./_09_task_management.md) | task_create/update/get/list tools, JSON persistence, dependency graph, /tasks command |
| 10 | [Skill System](./_10_skill_system.md) | Skill discovery, frontmatter stripping, $ARGUMENTS injection, AGENT.md vs skills |

## Quick Orientation

If you're new to the codebase, the three most important files to read first are:

- **`agentcli/agent.py`** — the central loop; everything flows through here
- **`agentcli/tools/__init__.py`** — the tool registry; defines what the model can do
- **`agentcli/cli.py`** — the entry point; how events get rendered and user input routed

## Key Design Goals

1. **Self-extending**: add a skill file → new capability, zero code changes
2. **Long-session capable**: preflight pipeline keeps context lean across hundreds of turns
3. **UI-decoupled**: agent yields events, CLI renders them — swap the UI without touching logic
4. **Minimally permissive**: every write/exec gated through the permission chain
