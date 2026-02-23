"""AGENT.md loading - user-level and project-level."""

from pathlib import Path


def load_agent_md(cwd: Path, git_root: str = "") -> str:
    """Load AGENT.md content from user home and project directories.

    Searches:
    1. ~/.agentcli/AGENT.md (user-level)
    2. AGENT.md in git root (if in a git repo)
    3. AGENT.md in cwd (if different from git root)
    """
    parts = []

    # User-level
    user_md = Path.home() / ".agentcli" / "AGENT.md"
    if user_md.is_file():
        try:
            content = user_md.read_text().strip()
            if content:
                parts.append(f"## User-level AGENT.md\n{content}")
        except Exception:
            pass

    # Git root level
    if git_root:
        git_md = Path(git_root) / "AGENT.md"
        if git_md.is_file():
            try:
                content = git_md.read_text().strip()
                if content:
                    parts.append(f"## Project AGENT.md ({git_root})\n{content}")
            except Exception:
                pass

    # CWD level (if different from git root)
    cwd_md = cwd / "AGENT.md"
    if cwd_md.is_file() and str(cwd) != git_root:
        try:
            content = cwd_md.read_text().strip()
            if content:
                parts.append(f"## Directory AGENT.md ({cwd})\n{content}")
        except Exception:
            pass

    return "\n\n".join(parts)
