"""Colors, Console instance, styles."""

from rich.console import Console
from rich.theme import Theme

CUSTOM_THEME = Theme({
    "tool.name": "bold cyan",
    "tool.param": "dim",
    "tool.value": "yellow",
    "thinking": "dim italic",
    "cost": "dim",
    "banner.title": "bold green",
    "banner.info": "dim",
    "error": "bold red",
    "success": "bold green",
    "warning": "bold yellow",
    "user.prompt": "bold blue",
})

console = Console(theme=CUSTOM_THEME)
