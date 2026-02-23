"""notebook_edit tool - edit Jupyter notebook cells."""

import json
from pathlib import Path
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "notebook_edit",
    "description": (
        "Edit a Jupyter notebook cell. Supports replace, insert, and delete modes."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "notebook_path": {
                "type": "string",
                "description": "Absolute path to the .ipynb file.",
            },
            "cell_number": {
                "type": "integer",
                "description": "0-indexed cell number to edit.",
            },
            "new_source": {
                "type": "string",
                "description": "New source content for the cell.",
            },
            "cell_type": {
                "type": "string",
                "enum": ["code", "markdown"],
                "description": "Cell type (for insert mode).",
            },
            "edit_mode": {
                "type": "string",
                "enum": ["replace", "insert", "delete"],
                "description": "Edit mode (default: replace).",
                "default": "replace",
            },
        },
        "required": ["notebook_path", "new_source"],
    },
}


def handle(notebook_path: str, new_source: str, cell_number: int = 0,
           cell_type: str = "code", edit_mode: str = "replace", **kwargs) -> ToolResult:
    try:
        p = Path(notebook_path)
        if not p.exists():
            return ToolResult(f"Error: file not found: {notebook_path}", is_error=True)

        nb = json.loads(p.read_text())
        cells = nb.get("cells", [])

        if edit_mode == "insert":
            new_cell = {
                "cell_type": cell_type,
                "source": new_source.split("\n"),
                "metadata": {},
            }
            if cell_type == "code":
                new_cell["execution_count"] = None
                new_cell["outputs"] = []
            cells.insert(cell_number, new_cell)
            nb["cells"] = cells
            p.write_text(json.dumps(nb, indent=1) + "\n")
            return ToolResult(f"Inserted {cell_type} cell at position {cell_number}")

        elif edit_mode == "delete":
            if cell_number >= len(cells):
                return ToolResult(
                    f"Error: cell {cell_number} doesn't exist (notebook has {len(cells)} cells)",
                    is_error=True,
                )
            cells.pop(cell_number)
            nb["cells"] = cells
            p.write_text(json.dumps(nb, indent=1) + "\n")
            return ToolResult(f"Deleted cell {cell_number}")

        else:  # replace
            if cell_number >= len(cells):
                return ToolResult(
                    f"Error: cell {cell_number} doesn't exist (notebook has {len(cells)} cells)",
                    is_error=True,
                )
            cells[cell_number]["source"] = new_source.split("\n")
            if cell_type:
                cells[cell_number]["cell_type"] = cell_type
            nb["cells"] = cells
            p.write_text(json.dumps(nb, indent=1) + "\n")
            return ToolResult(f"Replaced cell {cell_number}")

    except json.JSONDecodeError:
        return ToolResult(f"Error: invalid notebook JSON: {notebook_path}", is_error=True)
    except Exception as e:
        return ToolResult(f"Error: {e}", is_error=True)
