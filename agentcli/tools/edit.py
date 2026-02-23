"""edit_file tool - string replacement with replace_all, uniqueness checks, and line reporting."""

from pathlib import Path
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "edit_file",
    "description": (
        "Perform exact string replacements in a file. "
        "The old_string must match exactly (including whitespace and indentation). "
        "The edit FAILS if old_string is not unique — provide more surrounding context "
        "to make it unique, or use replace_all to change every occurrence. "
        "You MUST read the file with read_file before editing it."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path to the file to edit.",
            },
            "old_string": {
                "type": "string",
                "description": "The exact text to find and replace.",
            },
            "new_string": {
                "type": "string",
                "description": "The replacement text (must differ from old_string).",
            },
            "replace_all": {
                "type": "boolean",
                "description": "Replace ALL occurrences instead of just the first. Default: false.",
                "default": False,
            },
        },
        "required": ["file_path", "old_string", "new_string"],
    },
}


def handle(file_path: str, old_string: str, new_string: str,
           replace_all: bool = False, **kwargs) -> ToolResult:
    try:
        p = Path(file_path)
        if not p.exists():
            return ToolResult(f"Error: file not found: {file_path}", is_error=True)

        if old_string == new_string:
            return ToolResult(
                "Error: old_string and new_string are identical. No changes needed.",
                is_error=True,
            )

        original = p.read_text(errors="replace")

        if old_string not in original:
            # Try to be helpful — check for common issues
            stripped_old = old_string.strip()
            if stripped_old and stripped_old in original:
                return ToolResult(
                    f"Error: old_string not found in {file_path} (exact match). "
                    "However, a match was found ignoring leading/trailing whitespace. "
                    "Make sure indentation matches exactly. No changes made.",
                    is_error=True,
                )
            return ToolResult(
                f"Error: old_string not found in {file_path}. No changes made.",
                is_error=True,
            )

        count = original.count(old_string)
        if count > 1 and not replace_all:
            # Show line numbers of each match
            lines = original.split("\n")
            match_lines = []

            # For multi-line old_string, find the start line of each occurrence
            search_from = 0
            for _ in range(min(count, 10)):
                idx = original.index(old_string, search_from)
                line_num = original[:idx].count("\n") + 1
                match_lines.append(str(line_num))
                search_from = idx + 1

            locations = ", ".join(match_lines)
            extra = f" (and {count - 10} more)" if count > 10 else ""
            return ToolResult(
                f"Error: old_string found {count} times in {file_path} "
                f"at lines: {locations}{extra}. "
                "Provide more surrounding context to make the match unique, "
                "or use replace_all=true to replace all occurrences.",
                is_error=True,
            )

        if replace_all:
            updated = original.replace(old_string, new_string)
            p.write_text(updated)
            return ToolResult(f"Replaced {count} occurrence(s) in {file_path}")
        else:
            updated = original.replace(old_string, new_string, 1)
            p.write_text(updated)
            # Report the line number of the change
            idx = original.index(old_string)
            line_num = original[:idx].count("\n") + 1
            return ToolResult(f"File edited: {file_path} (line {line_num})")

    except Exception as e:
        return ToolResult(f"Error editing file: {e}", is_error=True)
