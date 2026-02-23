"""grep tool - content search with ripgrep, multiline, type filters, context, offset."""

import os
import re
import subprocess
from pathlib import Path
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "grep",
    "description": (
        "Search file contents for a regex pattern. Uses ripgrep (rg) if available, "
        "otherwise falls back to Python re. Supports full regex syntax, context lines, "
        "output modes, file type filtering, multiline matching, and result limiting."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "Regex pattern to search for (ripgrep syntax).",
            },
            "path": {
                "type": "string",
                "description": "File or directory to search. Defaults to cwd.",
            },
            "glob": {
                "type": "string",
                "description": 'Glob to filter files (e.g., "*.py", "*.{ts,tsx}").',
            },
            "type": {
                "type": "string",
                "description": "File type filter (e.g., 'py', 'js', 'rust', 'go'). Uses rg --type.",
            },
            "output_mode": {
                "type": "string",
                "enum": ["content", "files_with_matches", "count"],
                "description": "Output: 'content' (lines), 'files_with_matches' (paths), 'count'. Default: files_with_matches.",
                "default": "files_with_matches",
            },
            "case_insensitive": {
                "type": "boolean",
                "description": "Case insensitive search (-i). Default: false.",
                "default": False,
            },
            "multiline": {
                "type": "boolean",
                "description": "Enable multiline mode where . matches newlines (rg -U). Default: false.",
                "default": False,
            },
            "context_before": {
                "type": "integer",
                "description": "Lines to show before each match (-B). Content mode only.",
            },
            "context_after": {
                "type": "integer",
                "description": "Lines to show after each match (-A). Content mode only.",
            },
            "context": {
                "type": "integer",
                "description": "Lines before AND after each match (-C). Content mode only.",
            },
            "head_limit": {
                "type": "integer",
                "description": "Limit output to first N lines/entries.",
            },
            "offset": {
                "type": "integer",
                "description": "Skip first N entries before applying head_limit.",
            },
            "show_line_numbers": {
                "type": "boolean",
                "description": "Show line numbers in content mode (-n). Default: true.",
                "default": True,
            },
        },
        "required": ["pattern"],
    },
}


def _has_ripgrep() -> bool:
    try:
        subprocess.run(["rg", "--version"], capture_output=True, timeout=5)
        return True
    except Exception:
        return False


def _rg_search(pattern: str, path: str, glob_filter: str | None,
               type_filter: str | None, output_mode: str,
               case_insensitive: bool, multiline: bool,
               context_before: int | None, context_after: int | None,
               context: int | None, show_line_numbers: bool,
               head_limit: int | None, offset: int | None) -> str:
    cmd = ["rg", "--no-heading", "--color", "never"]

    if output_mode == "files_with_matches":
        cmd.append("--files-with-matches")
    elif output_mode == "count":
        cmd.append("--count")
    else:
        if show_line_numbers:
            cmd.append("--line-number")

    if case_insensitive:
        cmd.append("-i")
    if multiline:
        cmd.extend(["-U", "--multiline-dotall"])
    if glob_filter:
        cmd.extend(["--glob", glob_filter])
    if type_filter:
        cmd.extend(["--type", type_filter])

    # Context flags (content mode only)
    if output_mode == "content":
        if context:
            cmd.extend(["-C", str(context)])
        else:
            if context_before:
                cmd.extend(["-B", str(context_before)])
            if context_after:
                cmd.extend(["-A", str(context_after)])

    cmd.extend(["--", pattern, path])

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    output = result.stdout.strip()

    # Apply offset and head_limit
    if output and (offset or head_limit):
        lines = output.split("\n")
        start = offset or 0
        lines = lines[start:]
        if head_limit:
            lines = lines[:head_limit]
        output = "\n".join(lines)

    return output


def _py_search(pattern: str, path: str, glob_filter: str | None,
               output_mode: str, case_insensitive: bool,
               multiline: bool, head_limit: int | None,
               offset: int | None) -> str:
    flags = re.IGNORECASE if case_insensitive else 0
    if multiline:
        flags |= re.DOTALL | re.MULTILINE
    try:
        regex = re.compile(pattern, flags)
    except re.error as e:
        return f"Invalid regex: {e}"

    search_path = Path(path)
    glob_pat = glob_filter or "**/*"
    matches = []
    skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", "dist", "build"}

    if search_path.is_file():
        files = [search_path]
    else:
        files = sorted(f for f in search_path.glob(glob_pat) if f.is_file())

    for filepath in files:
        parts = filepath.relative_to(search_path).parts if search_path.is_dir() else ()
        if any(p in skip_dirs for p in parts):
            continue
        try:
            text = filepath.read_text(errors="replace")
        except Exception:
            continue

        if output_mode == "files_with_matches":
            if regex.search(text):
                matches.append(str(filepath))
        elif output_mode == "count":
            count = len(regex.findall(text))
            if count:
                matches.append(f"{filepath}:{count}")
        else:
            for i, line in enumerate(text.split("\n"), 1):
                if regex.search(line):
                    matches.append(f"{filepath}:{i}:{line}")

        if head_limit and not offset and len(matches) >= head_limit:
            break

    # Apply offset and limit
    start = offset or 0
    result_list = matches[start:]
    if head_limit:
        result_list = result_list[:head_limit]

    return "\n".join(result_list)


def handle(pattern: str, path: str | None = None, output_mode: str = "files_with_matches",
           case_insensitive: bool = False, multiline: bool = False,
           context_before: int | None = None, context_after: int | None = None,
           context: int | None = None, head_limit: int | None = None,
           offset: int | None = None, show_line_numbers: bool = True,
           **kwargs) -> ToolResult:
    glob_filter = kwargs.get("glob")
    type_filter = kwargs.get("type")
    search_path = path or os.getcwd()

    try:
        if _has_ripgrep():
            result = _rg_search(
                pattern, search_path, glob_filter, type_filter, output_mode,
                case_insensitive, multiline,
                context_before, context_after, context,
                show_line_numbers, head_limit, offset,
            )
        else:
            result = _py_search(
                pattern, search_path, glob_filter, output_mode,
                case_insensitive, multiline, head_limit, offset,
            )

        if not result:
            return ToolResult("No matches found.")

        if len(result) > 30000:
            result = result[:30000] + "\n\n... (output truncated)"

        return ToolResult(result)
    except subprocess.TimeoutExpired:
        return ToolResult("Error: search timed out after 30s", is_error=True)
    except Exception as e:
        return ToolResult(f"Error: {e}", is_error=True)
