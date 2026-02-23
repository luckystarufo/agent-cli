"""Tool permission checks and user prompts.

Supports:
- Read-only tools always allowed
- Per-tool "always allow" for the session
- Per-path regex matching for file operations
- Settings from ~/.agentcli/settings.json
"""

import json
import re
from pathlib import Path
from agentcli.tools import READ_ONLY_TOOLS
from agentcli.ui.theme import console

# Session state
_always_allowed_tools: set[str] = set()
_always_allowed_paths: dict[str, list[re.Pattern]] = {}  # tool -> [path patterns]
_settings_loaded = False
_settings_allow_rules: list[dict] = []


def _load_settings():
    """Load permission rules from ~/.agentcli/settings.json if it exists."""
    global _settings_loaded, _settings_allow_rules
    if _settings_loaded:
        return
    _settings_loaded = True

    settings_path = Path.home() / ".agentcli" / "settings.json"
    if not settings_path.is_file():
        return

    try:
        data = json.loads(settings_path.read_text())
        _settings_allow_rules = data.get("permissions", {}).get("allow", [])
    except Exception:
        pass


def _check_settings_rules(tool_name: str, tool_input: dict) -> bool:
    """Check if a tool call is allowed by settings.json rules."""
    _load_settings()
    for rule in _settings_allow_rules:
        rule_tool = rule.get("tool", "")
        if rule_tool == tool_name or rule_tool == "*":
            # Check path pattern if present
            pattern = rule.get("path_pattern")
            if pattern:
                path = _extract_path(tool_input)
                if path and re.match(pattern, path):
                    return True
            else:
                return True
    return False


def _extract_path(tool_input: dict) -> str:
    """Extract the primary file path from tool input."""
    for key in ("file_path", "path", "notebook_path", "cwd"):
        if key in tool_input:
            return str(tool_input[key])
    if "command" in tool_input:
        return tool_input["command"]
    return ""


def check_permission(tool_name: str, tool_input: dict) -> tuple[bool, str]:
    """Check if a tool is allowed to run.

    Returns (allowed, message).
    """
    # Read-only tools — always allowed
    if tool_name in READ_ONLY_TOOLS:
        return True, ""

    # Session-level always-allow
    if tool_name in _always_allowed_tools:
        return True, ""

    # Check per-path patterns
    if tool_name in _always_allowed_paths:
        path = _extract_path(tool_input)
        for pattern in _always_allowed_paths[tool_name]:
            if pattern.search(path):
                return True, ""

    # Check settings.json rules
    if _check_settings_rules(tool_name, tool_input):
        return True, ""

    # Prompt the user
    desc = _describe_action(tool_name, tool_input)
    return _prompt_user(tool_name, tool_input, desc)


def _describe_action(tool_name: str, tool_input: dict) -> str:
    """Build a human-readable description of the tool action."""
    if tool_name == "bash":
        cmd = tool_input.get("command", "???")
        # Truncate long commands
        if len(cmd) > 120:
            cmd = cmd[:117] + "..."
        return f"Run: {cmd}"
    elif tool_name == "write_file":
        path = tool_input.get("file_path", tool_input.get("path", "???"))
        content = tool_input.get("content", "")
        lines = content.count("\n") + 1
        return f"Write {path} ({lines} lines)"
    elif tool_name == "edit_file":
        path = tool_input.get("file_path", tool_input.get("path", "???"))
        return f"Edit {path}"
    elif tool_name == "notebook_edit":
        path = tool_input.get("notebook_path", "???")
        mode = tool_input.get("edit_mode", "replace")
        return f"Notebook {mode}: {path}"
    else:
        return f"{tool_name}: {_extract_path(tool_input)}"


def _prompt_user(tool_name: str, tool_input: dict, description: str) -> tuple[bool, str]:
    """Interactive permission prompt."""
    try:
        console.print(f"\n  [yellow]⚡ {description}[/yellow]")
        response = console.input("  Allow? \\[[bold]y[/bold]]es / \\[[bold]n[/bold]]o / "
                                 "\\[[bold]a[/bold]]lways this tool / "
                                 "allow this \\[[bold]p[/bold]]ath pattern: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False, "Permission denied (interrupted)"

    if response in ("y", "yes", ""):
        return True, ""
    elif response in ("a", "always"):
        _always_allowed_tools.add(tool_name)
        return True, ""
    elif response in ("p", "path"):
        # Allow all future operations on this path
        path = _extract_path(tool_input)
        if path:
            try:
                pattern = re.compile(re.escape(path))
                _always_allowed_paths.setdefault(tool_name, []).append(pattern)
            except re.error:
                pass
        return True, ""
    else:
        return False, "Permission denied by user"


def reset_permissions():
    """Reset all session permissions."""
    global _settings_loaded
    _always_allowed_tools.clear()
    _always_allowed_paths.clear()
    _settings_loaded = False
    _settings_allow_rules.clear()
