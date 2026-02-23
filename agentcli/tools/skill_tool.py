"""Skill tool - load and execute markdown-based skills (slash commands).

Implements the same pattern as's Skill tool (s05).
Skills are markdown files discovered in:
  1. <project>/.agentcli/skills/<name>.md
  2. ~/.agentcli/skills/<name>.md
"""

from pathlib import Path

from agentcli.tools.base import ToolResult


_cwd: Path | None = None


def set_skills_cwd(cwd: Path):
    """Set the project working directory for skill discovery. Called on agent init."""
    global _cwd
    _cwd = cwd


SKILL_TOOL_DEF = {
    "name": "skill",
    "description": (
        "Load and execute a skill from the skills directory. "
        "Skills are markdown files in .agentcli/skills/ (project) or ~/.agentcli/skills/ (user). "
        "The skill content is returned as instructions to follow. "
        "Use when the user invokes a slash command like /commit or /review-pr."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "skill": {
                "type": "string",
                "description": "Skill name (filename without .md, e.g. 'commit' or 'review-pr').",
            },
            "args": {
                "type": "string",
                "description": "Optional arguments passed to the skill (replaces $ARGUMENTS).",
                "default": "",
            },
        },
        "required": ["skill"],
    },
}


def _find_skill(name: str) -> Path | None:
    """Search project then user skill directories."""
    name = name.lstrip("/")
    candidates: list[Path] = []

    if _cwd:
        candidates.append(_cwd / ".agentcli" / "skills" / f"{name}.md")

    candidates.append(Path.home() / ".agentcli" / "skills" / f"{name}.md")

    for path in candidates:
        if path.exists():
            return path
    return None


def handle(skill: str, args: str = "", **kwargs) -> ToolResult:
    path = _find_skill(skill)
    if not path:
        searched = []
        if _cwd:
            searched.append(str(_cwd / ".agentcli" / "skills"))
        searched.append(str(Path.home() / ".agentcli" / "skills"))
        return ToolResult(
            f"Skill '{skill}' not found.\nSearched in:\n" + "\n".join(f"  {p}" for p in searched),
            is_error=True,
        )

    content = path.read_text(encoding="utf-8")

    # Strip YAML frontmatter if present
    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            content = content[end + 3:].lstrip("\n")

    # Inject arguments
    if args:
        content = content.replace("$ARGUMENTS", args).replace("{{args}}", args)

    return ToolResult(f"Skill '{skill}' loaded from {path}.\n\n{content}")
