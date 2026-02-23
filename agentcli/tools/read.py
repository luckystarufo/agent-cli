"""read_file tool - read files with line numbers, offset, limit, images, PDFs."""

import json
import mimetypes
import base64
from pathlib import Path
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "read_file",
    "description": (
        "Read the contents of a file at the given path. Returns content with line numbers "
        "(cat -n format). Use offset and limit for large files. "
        "Can read text files, images (PNG, JPG — content is described), PDFs (use pages param "
        "for large PDFs), and Jupyter notebooks (.ipynb)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path to the file to read.",
            },
            "offset": {
                "type": "integer",
                "description": "Line number to start reading from (1-based). Optional.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of lines to read. Optional (default: 2000).",
            },
            "pages": {
                "type": "string",
                "description": (
                    "Page range for PDF files (e.g., '1-5', '3', '10-20'). "
                    "Only for PDFs. Max 20 pages per request."
                ),
            },
        },
        "required": ["file_path"],
    },
}

# Image extensions
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico"}

# Binary extensions that are never useful to read as text
BINARY_EXTS = {
    ".exe", ".dll", ".so", ".dylib", ".bin", ".dat", ".db", ".sqlite",
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".mp3", ".mp4", ".avi", ".mov", ".mkv", ".flac", ".wav",
    ".o", ".a", ".pyc", ".pyo", ".class", ".jar",
}


def _read_notebook(p: Path) -> str:
    """Read a Jupyter notebook and format cells with outputs."""
    nb = json.loads(p.read_text())
    cells = nb.get("cells", [])
    parts = []

    for i, cell in enumerate(cells):
        cell_type = cell.get("cell_type", "code")
        source = "".join(cell.get("source", []))
        parts.append(f"--- Cell {i} ({cell_type}) ---")
        parts.append(source)

        # Show outputs for code cells
        outputs = cell.get("outputs", [])
        for output in outputs:
            output_type = output.get("output_type", "")
            if output_type == "stream":
                text = "".join(output.get("text", []))
                parts.append(f"[output: stream]\n{text}")
            elif output_type in ("execute_result", "display_data"):
                data = output.get("data", {})
                if "text/plain" in data:
                    text = "".join(data["text/plain"])
                    parts.append(f"[output: {output_type}]\n{text}")
            elif output_type == "error":
                ename = output.get("ename", "")
                evalue = output.get("evalue", "")
                parts.append(f"[error: {ename}: {evalue}]")
        parts.append("")

    return "\n".join(parts)


def handle(file_path: str, offset: int = 1, limit: int = 2000,
           pages: str | None = None, **kwargs) -> ToolResult:
    try:
        p = Path(file_path)
        if not p.exists():
            return ToolResult(f"Error: file not found: {file_path}", is_error=True)
        if not p.is_file():
            return ToolResult(f"Error: not a file (maybe a directory?): {file_path}", is_error=True)

        suffix = p.suffix.lower()
        size = p.stat().st_size

        # Binary files — refuse
        if suffix in BINARY_EXTS:
            return ToolResult(f"(binary file: {suffix}, {size:,} bytes)")

        # Images — describe what we can
        if suffix in IMAGE_EXTS:
            return ToolResult(
                f"(image file: {p.name}, {size:,} bytes)\n"
                "Image content cannot be displayed in text mode. "
                "Use bash to run image analysis tools if needed."
            )

        # PDFs
        if suffix == ".pdf":
            return _read_pdf(p, pages)

        # Jupyter notebooks
        if suffix == ".ipynb":
            try:
                content = _read_notebook(p)
                return ToolResult(content)
            except Exception as e:
                return ToolResult(f"Error reading notebook: {e}", is_error=True)

        # Binary detection for unknown extensions
        try:
            raw = p.read_bytes()[:8192]
            if b"\x00" in raw:
                return ToolResult(f"(binary file, {size:,} bytes)")
        except Exception:
            pass

        # Normal text file
        text = p.read_text(errors="replace")
        lines = text.split("\n")
        total = len(lines)

        # Apply offset (1-based)
        start = max(0, offset - 1)
        end = start + limit
        selected = lines[start:end]

        # Format with line numbers (cat -n style)
        numbered = []
        for i, line in enumerate(selected, start=start + 1):
            if len(line) > 2000:
                line = line[:2000] + "... (truncated)"
            numbered.append(f"{i:>6}\t{line}")

        result = "\n".join(numbered)

        if end < total:
            result += f"\n\n(showing lines {start+1}-{min(end, total)} of {total} total)"

        return ToolResult(result)
    except Exception as e:
        return ToolResult(f"Error reading file: {e}", is_error=True)


def _read_pdf(p: Path, pages: str | None) -> ToolResult:
    """Read a PDF file, optionally specific pages."""
    try:
        import subprocess
        # Use pdftotext if available
        cmd = ["pdftotext"]
        if pages:
            # Parse page range
            parts = pages.split("-")
            if len(parts) == 2:
                cmd.extend(["-f", parts[0].strip(), "-l", parts[1].strip()])
            elif len(parts) == 1:
                cmd.extend(["-f", parts[0].strip(), "-l", parts[0].strip()])
        cmd.extend([str(p), "-"])

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode == 0 and result.stdout.strip():
            content = result.stdout
            if len(content) > 50000:
                content = content[:50000] + "\n\n... (content truncated)"
            return ToolResult(content)
    except FileNotFoundError:
        pass  # pdftotext not installed
    except Exception:
        pass

    size = p.stat().st_size
    return ToolResult(
        f"(PDF file: {p.name}, {size:,} bytes)\n"
        "Install pdftotext (poppler-utils) for PDF text extraction, "
        "or use bash to run other PDF tools."
    )
