"""Base types for tools."""

from dataclasses import dataclass


@dataclass
class ToolResult:
    output: str
    is_error: bool = False
