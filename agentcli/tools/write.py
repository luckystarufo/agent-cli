"""write_file tool - create or overwrite files."""

from pathlib import Path
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "write_file",
    "description": (
        "Create or overwrite a file with the given content. "
        "If the file already exists, you MUST read it first with read_file. "
        "NEVER proactively create documentation files (*.md, README) unless explicitly asked. "
        "ALWAYS prefer editing existing files over creating new ones."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path to the file to write.",
            },
            "content": {
                "type": "string",
                "description": "The complete content to write to the file.",
            },
        },
        "required": ["file_path", "content"],
    },
}


def handle(file_path: str, content: str, **kwargs) -> ToolResult:
    try:
        p = Path(file_path)

        is_new = not p.exists()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)

        num_lines = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
        action = "Created" if is_new else "Wrote"
        return ToolResult(f"{action}: {file_path} ({len(content)} bytes, {num_lines} lines)")
    except Exception as e:
        return ToolResult(f"Error writing file: {e}", is_error=True)
