# 07 — Memory, Configuration & Prompt Caching

Three mechanisms give the agent persistent knowledge across sessions: the
hierarchical `AGENT.md` loader, the markdown-based skills system, and the
structured system prompt with Anthropic prompt caching.

---

## AGENT.md Hierarchy (`memory.py`)

`load_agent_md()` concatenates up to three instruction files at startup:

```
Priority (lowest → highest, later sections override earlier):

1. ~/.agentcli/AGENT.md          user-level: personal preferences, always applied
2. <git-root>/AGENT.md         project-level: team conventions, checked into repo
3. <cwd>/AGENT.md              directory-level: per-folder overrides
```

Each found file is labelled with a section header and included verbatim:

```
## User-level AGENT.md
<content>

## Project AGENT.md (/path/to/repo)
<content>
```

The combined string is injected into the system prompt as Block 3 (see below).
Files that don't exist are silently skipped. This means the agent knows about
project conventions on the very first turn without the user having to explain
anything.

**What to put in AGENT.md**: code style rules, test commands, forbidden
patterns, architecture constraints, preferred libraries, commit message format.
See `/init` to generate a template.

---

## Skill System (`skill_tool.py`)

Skills are markdown files that act as reusable, invocable instructions:

```
Search order:
1. <project-cwd>/.agentcli/skills/<name>.md
2. ~/.agentcli/skills/<name>.md
```

The model calls `skill(skill="commit")` and receives the file contents as a
`ToolResult`. The skill content becomes the model's instructions for that
sub-task. The skill file can use `$ARGUMENTS` as a placeholder for dynamic
input.

```markdown
# commit.md
Review staged changes with `git diff --staged`.
Write a commit message following these rules:
- First line: imperative, ≤ 72 chars
- Body: explain *why*, not *what*
- End with: Co-Authored-By: AgentCLI <noreply@agentcli.dev>

Staged diff: $ARGUMENTS
```

Invocation: `skill(skill="commit", args="$(git diff --staged)")`

Skills are the primary mechanism for the agent to **self-extend**: add a new
`.agentcli/skills/review-pr.md` and the model can immediately use it with
`skill(skill="review-pr")`.

---

## System Prompt Structure (`system_prompt.py`)

The system prompt is sent as a **list of content blocks** rather than a plain
string. This enables Anthropic's prompt caching:

```python
blocks = [
    # Block 1: Base behavioural spec (~4000 tokens, never changes)
    {
        "type": "text",
        "text": BASE_PROMPT,
        "cache_control": {"type": "ephemeral"},
    },
    # Block 2: Environment snapshot (date, cwd, git branch, available tools)
    {
        "type": "text",
        "text": env_info,
        "cache_control": {"type": "ephemeral"},
    },
    # Block 3: AGENT.md (only if non-empty)
    {
        "type": "text",
        "text": agent_md_content,
        "cache_control": {"type": "ephemeral"},
    },
]
```

### Prompt Caching

`cache_control: {type: ephemeral}` tells Anthropic to cache these blocks on
their servers for up to 5 minutes. On subsequent calls within the same session,
the cached blocks are sent as `cache_read_input_tokens` at ~10× lower cost
than regular input tokens.

In practice this means: the first call in a session pays full price for the
system prompt; every subsequent call (the tool loop, follow-up turns) reads it
from cache. Over a 20-turn session this can cut system prompt costs by 90%.

The cost tracker records both `cache_read` and `cache_creation` tokens
separately so the savings are visible via `/cost`.

---

## Configuration (`config.py`)

```python
@dataclass
class Config:
    model: str = "claude-sonnet-4-6"
    api_key: str = ""
    cwd: Path = field(default_factory=Path.cwd)
    git: GitInfo = field(default_factory=GitInfo)
    max_tokens: int = 16384
    thinking_budget: int = 10000
```

`Config.__post_init__` resolves `cwd` to an absolute path and runs
`detect_git()` to snapshot the git state (root, branch, dirty flag). This
snapshot is used in:
- The system prompt environment block
- `memory.py` to find the project-level `AGENT.md`
- `compact.py` for identity re-injection after compaction

`thinking_budget` controls how many tokens the model can spend on extended
thinking (`claude-opus-4-6` only). Set to 0 to disable. At 10k tokens, the
model gets meaningful planning bandwidth for complex tasks without excessive
cost.

---

## .env Loading

`cli.py` loads `.env` from the working directory at startup before any config
is read:

```python
try:
    from dotenv import load_dotenv
    load_dotenv(Path.cwd() / ".env")
except ImportError:
    # manual parser fallback — no dependency required
```

This means `ANTHROPIC_API_KEY` and `BRAVE_SEARCH_API_KEY` can live in a `.env`
file rather than the shell environment.
