# 10 — Skill System

Skills are markdown files that define reusable, named workflows the model can
invoke on demand. They let users extend the agent's behaviour without writing
Python — just drop a `.md` file into a skills directory.

---

## Discovery Order

The `skill` tool searches two locations, project before user:

```
1. <project-cwd>/.agentcli/skills/<name>.md    (project-level, team-specific)
2. ~/.agentcli/skills/<name>.md                (user-level, personal workflows)
```

This mirrors the `AGENT.md` hierarchy: project overrides user.

---

## File Format

A skill file is plain markdown. An optional YAML frontmatter block (delimited
by `---`) is stripped before the content is returned to the model:

```markdown
---
title: Commit
description: Create a conventional git commit
---
Review staged changes with `git diff --staged`, write a concise commit message
following Conventional Commits format, and run `git commit`.

Use: $ARGUMENTS as the commit scope if provided.
```

The token `$ARGUMENTS` (and `{{args}}`) is replaced with the `args` parameter
at load time, allowing callers to pass dynamic input:

```python
skill(skill="commit", args="fix login bug")
# $ARGUMENTS → "fix login bug"
```

---

## Invocation

The model calls the `skill` tool:

```python
skill(skill="review-pr", args="123")
```

The tool loads the file, strips frontmatter, injects `args`, and returns the
content as a `ToolResult`. The model then reads the instructions and follows
them within the same turn — it is not a subprocess or a new agent.

---

## Creating a Skill

1. Create the directory if it doesn't exist:
   ```bash
   mkdir -p .agentcli/skills
   ```

2. Write the skill file:
   ```bash
   cat > .agentcli/skills/deploy.md << 'EOF'
   Run the full deployment pipeline for environment: $ARGUMENTS

   Steps:
   1. Run `make test` — abort on failure
   2. Run `make build`
   3. Run `make deploy ENV=$ARGUMENTS`
   4. Verify with `make smoke-test ENV=$ARGUMENTS`
   EOF
   ```

3. Invoke during a session:
   > Use the deploy skill for staging

   The model calls `skill(skill="deploy", args="staging")` and executes the
   steps using its available tools.

---

## Difference from AGENT.md

| | `AGENT.md` | Skills |
|---|---|---|
| Loaded | Always, at startup | On-demand via `skill` tool |
| Purpose | Persistent project conventions | Named reusable workflows |
| Scope | Whole session | Single invocation |
| Override | Appended to system prompt | Returned as tool result |

Use `AGENT.md` for rules that should always apply (code style, forbidden
commands). Use skills for procedures that are invoked occasionally (deploy,
review PR, generate changelog).

---

## Implementation Reference

| Concern | Location |
|---|---|
| Skill discovery and loading | `agentcli/tools/skill_tool.py` |
| CWD registration | `Agent.__init__` → `set_skills_cwd(config.cwd)` |
| Tool definition | `SKILL_TOOL_DEF` in `skill_tool.py` |
| Registration | `agentcli/tools/__init__.py` |
