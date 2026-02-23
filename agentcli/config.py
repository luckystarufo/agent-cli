"""Settings, model defaults, git detection."""

import os
import subprocess
from pathlib import Path
from dataclasses import dataclass, field


DEFAULT_MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 16384
THINKING_BUDGET = 10000


@dataclass
class GitInfo:
    is_repo: bool = False
    root: str = ""
    branch: str = ""
    dirty: bool = False


def detect_git(cwd: str | Path) -> GitInfo:
    """Detect git repository information from the given directory."""
    try:
        root = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, cwd=str(cwd), timeout=5,
        )
        if root.returncode != 0:
            return GitInfo()

        branch = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, cwd=str(cwd), timeout=5,
        )

        status = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True, text=True, cwd=str(cwd), timeout=5,
        )

        return GitInfo(
            is_repo=True,
            root=root.stdout.strip(),
            branch=branch.stdout.strip() if branch.returncode == 0 else "",
            dirty=bool(status.stdout.strip()) if status.returncode == 0 else False,
        )
    except Exception:
        return GitInfo()


@dataclass
class Config:
    model: str = ""  # "" means auto-select; resolved in __post_init__
    api_key: str = ""
    cwd: Path = field(default_factory=lambda: Path.cwd())
    git: GitInfo = field(default_factory=GitInfo)
    max_tokens: int = MAX_TOKENS
    thinking_budget: int = THINKING_BUDGET
    vllm_base_url: str = ""       # e.g. "http://localhost:8000/v1"; enables local model mode
    vllm_model: str = ""          # model name that routes to vLLM (e.g. "qwen-coder")
    vllm_context_length: int = 0  # total context window (input+output); 0 = unknown

    @property
    def is_local(self) -> bool:
        """True when the current model should route to the local vLLM server."""
        return bool(self.vllm_base_url) and bool(self.vllm_model) and self.model == self.vllm_model

    def __post_init__(self):
        self.cwd = Path(self.cwd).resolve()
        if not self.vllm_base_url:
            self.vllm_base_url = os.environ.get("VLLM_BASE_URL", "")
        if not self.vllm_model:
            self.vllm_model = os.environ.get("VLLM_MODEL", "")
        if not self.vllm_context_length:
            raw = os.environ.get("VLLM_MAX_CONTEXT", "")
            self.vllm_context_length = int(raw) if raw.isdigit() else 0
        # Auto-select model only when not explicitly provided.
        # If a local backend is configured, prefer the vLLM model; otherwise
        # fall back to the Anthropic default.
        if not self.model:
            if self.vllm_base_url and self.vllm_model:
                self.model = self.vllm_model
            else:
                self.model = DEFAULT_MODEL
        if not self.api_key:
            self.api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        self.git = detect_git(self.cwd)
