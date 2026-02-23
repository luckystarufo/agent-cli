"""Token and cost tracking per model, cache-aware."""

from dataclasses import dataclass

# Pricing per million tokens: (input, output, cache_read, cache_write)
MODEL_PRICING: dict[str, tuple[float, float, float, float]] = {
    # Anthropic model family (4.6)
    "claude-opus-4-6": (15.0, 75.0, 1.50, 18.75),
    "claude-sonnet-4-6": (3.0, 15.0, 0.30, 3.75),
    # Anthropic model family (4.5)
    "claude-haiku-4-5": (1.0, 5.0, 0.10, 1.25),
    # Anthropic model family (4)
    "claude-sonnet-4-20250514": (3.0, 15.0, 0.30, 3.75),
    "claude-opus-4-20250514": (15.0, 75.0, 1.50, 18.75),
    # Anthropic model family (3.5)
    "claude-3-5-sonnet": (3.0, 15.0, 0.30, 3.75),
    "claude-3-5-haiku": (0.80, 4.0, 0.08, 1.0),
    # Anthropic model family (3)
    "claude-3-haiku": (0.25, 1.25, 0.03, 0.30),
    "default": (3.0, 15.0, 0.30, 3.75),
}


@dataclass
class CostTracker:
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_cache_creation_tokens: int = 0
    turn_input_tokens: int = 0
    turn_output_tokens: int = 0
    turn_cache_read_tokens: int = 0
    turn_cache_creation_tokens: int = 0
    turns: int = 0
    model: str = ""

    def add_usage(self, input_tokens: int, output_tokens: int,
                  cache_read_tokens: int = 0, cache_creation_tokens: int = 0):
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_cache_read_tokens += cache_read_tokens
        self.total_cache_creation_tokens += cache_creation_tokens
        self.turn_input_tokens += input_tokens
        self.turn_output_tokens += output_tokens
        self.turn_cache_read_tokens += cache_read_tokens
        self.turn_cache_creation_tokens += cache_creation_tokens

    def reset_turn(self):
        self.turn_input_tokens = 0
        self.turn_output_tokens = 0
        self.turn_cache_read_tokens = 0
        self.turn_cache_creation_tokens = 0
        self.turns += 1

    @property
    def is_local(self) -> bool:
        """True for non-Anthropic models routed through a local vLLM server."""
        return not self.model.startswith("claude")

    def _get_pricing(self) -> tuple[float, float, float, float]:
        if self.is_local:
            return (0.0, 0.0, 0.0, 0.0)
        for key, pricing in MODEL_PRICING.items():
            if key != "default" and key in self.model:
                return pricing
        return MODEL_PRICING["default"]

    def _cost(self, input_tok: int, output_tok: int,
              cache_read: int = 0, cache_write: int = 0) -> float:
        inp_price, out_price, cache_r_price, cache_w_price = self._get_pricing()
        return (
            input_tok * inp_price +
            output_tok * out_price +
            cache_read * cache_r_price +
            cache_write * cache_w_price
        ) / 1_000_000

    @property
    def turn_cost(self) -> float:
        return self._cost(
            self.turn_input_tokens, self.turn_output_tokens,
            self.turn_cache_read_tokens, self.turn_cache_creation_tokens,
        )

    @property
    def session_cost(self) -> float:
        return self._cost(
            self.total_input_tokens, self.total_output_tokens,
            self.total_cache_read_tokens, self.total_cache_creation_tokens,
        )

    def format_turn(self) -> str:
        if self.is_local:
            return f"local | {self.turn_input_tokens:,} in / {self.turn_output_tokens:,} out"
        parts = [
            f"${self.turn_cost:.4f} this turn",
            f"${self.session_cost:.4f} session",
            f"{self.turn_input_tokens:,} in / {self.turn_output_tokens:,} out",
        ]
        if self.turn_cache_read_tokens:
            parts.append(f"{self.turn_cache_read_tokens:,} cached")
        return " | ".join(parts)

    def format_session(self) -> str:
        lines = [
            f"Session ({self.turns} turns):",
            f"  Input tokens:       {self.total_input_tokens:,}",
            f"  Output tokens:      {self.total_output_tokens:,}",
        ]
        if self.is_local:
            lines.append("  Total cost:         local (no API cost)")
        else:
            if self.total_cache_read_tokens:
                lines.append(f"  Cache read tokens:  {self.total_cache_read_tokens:,}")
            if self.total_cache_creation_tokens:
                lines.append(f"  Cache write tokens: {self.total_cache_creation_tokens:,}")
            lines.append(f"  Total cost:         ${self.session_cost:.4f}")
        return "\n".join(lines)
