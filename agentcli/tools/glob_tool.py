"""glob tool - file pattern matching, recursive .gitignore-aware."""

import os
from pathlib import Path
from agentcli.tools.base import ToolResult

TOOL_DEF = {
    "name": "glob",
    "description": (
        "Fast file pattern matching. Returns paths sorted by modification time (most recent first). "
        "Supports patterns like '**/*.py' or 'src/**/*.ts'. "
        "Respects .gitignore patterns. Filters out .git, node_modules, __pycache__, .venv."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": 'Glob pattern to match (e.g., "**/*.py", "src/**/*.ts").',
            },
            "path": {
                "type": "string",
                "description": "Directory to search in. Defaults to cwd. "
                               "IMPORTANT: Omit to use default. Do NOT pass 'undefined' or 'null'.",
            },
        },
        "required": ["pattern"],
    },
}

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox",
             "dist", "build", ".mypy_cache", ".pytest_cache", ".ruff_cache",
             ".next", ".nuxt", "target", "coverage", ".cache"}


def _load_gitignore_specs(directory: Path) -> list:
    """Load .gitignore patterns walking up to git root."""
    specs = []
    try:
        import pathspec

        current = directory
        while True:
            gitignore = current / ".gitignore"
            if gitignore.is_file():
                patterns = gitignore.read_text().splitlines()
                spec = pathspec.PathSpec.from_lines("gitwildmatch", patterns)
                specs.append((current, spec))

            # Stop at git root or filesystem root
            git_dir = current / ".git"
            if git_dir.exists() or current == current.parent:
                break
            current = current.parent
    except ImportError:
        pass
    return specs


def _is_ignored(file_path: Path, base: Path, specs: list) -> bool:
    """Check if a file matches any gitignore spec."""
    for spec_root, spec in specs:
        try:
            rel = file_path.relative_to(spec_root)
            if spec.match_file(str(rel)):
                return True
        except ValueError:
            continue
    return False


def handle(pattern: str, path: str | None = None, **kwargs) -> ToolResult:
    try:
        base = Path(path) if path else Path.cwd()
        if not base.exists():
            return ToolResult(f"Error: directory not found: {base}", is_error=True)
        if not base.is_dir():
            return ToolResult(f"Error: not a directory: {base}", is_error=True)

        matches = list(base.glob(pattern))

        # Filter out skip directories
        filtered = []
        for m in matches:
            try:
                parts = m.relative_to(base).parts
            except ValueError:
                parts = m.parts
            if not any(part in SKIP_DIRS for part in parts):
                filtered.append(m)

        # Apply gitignore filtering
        specs = _load_gitignore_specs(base)
        if specs:
            filtered = [m for m in filtered if not _is_ignored(m, base, specs)]

        # Sort by mtime (most recent first)
        def safe_mtime(p: Path) -> float:
            try:
                return p.stat().st_mtime
            except OSError:
                return 0.0

        filtered.sort(key=safe_mtime, reverse=True)

        if not filtered:
            return ToolResult("No matches found.")

        lines = [str(m) for m in filtered[:1000]]
        result = "\n".join(lines)
        if len(filtered) > 1000:
            result += f"\n\n({len(filtered)} total matches, showing first 1000)"

        return ToolResult(result)
    except Exception as e:
        return ToolResult(f"Error: {e}", is_error=True)
