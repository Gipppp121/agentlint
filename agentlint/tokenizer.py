"""Zero-dependency BPE-calibrated token estimator and startup context cost profiler."""

from __future__ import annotations

import math
import re
from .models import CostEstimate

_TOKEN_CHUNK_RE = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+(?:\.[0-9]+)?|[^\sA-Za-z0-9_]+|\n"
)

DEFAULT_MODEL_RATES: tuple[tuple[str, float, float], ...] = (
    ("GPT-6.3 Astra", 2.50, 0.25),
    ("Claude Sonnet 4.6", 3.00, 0.30),
    ("Claude Opus 4.6", 15.00, 1.50),
    ("Gemini 3 Pro", 1.25, 0.125),
)


def estimate_tokens(text: str) -> int:
    """Estimate BPE token count for Markdown and code instructions."""
    if not text:
        return 0
    total = 0.0
    for chunk in _TOKEN_CHUNK_RE.findall(text):
        if chunk == "\n":
            total += 0.35
        elif chunk[0].isalpha() or chunk[0] == "_":
            if len(chunk) <= 7:
                total += 1.0
            else:
                total += math.ceil(len(chunk) / 5.2)
        elif chunk[0].isdigit():
            total += math.ceil(len(chunk) / 3.0)
        else:
            total += max(1.0, math.ceil(len(chunk) / 2.2))
    return max(1, int(round(total)))


def estimate_costs(
    total_tokens: int,
    rates: tuple[tuple[str, float, float], ...] = DEFAULT_MODEL_RATES,
) -> list[CostEstimate]:
    """Compute startup context cost per 1,000 agent turns (uncached vs prompt-cached)."""
    estimates: list[CostEstimate] = []
    tokens_per_1k_turns = total_tokens * 1_000
    for model, uncached_rate, cached_rate in rates:
        uncached_cost = (tokens_per_1k_turns / 1_000_000) * uncached_rate
        cached_cost = (tokens_per_1k_turns / 1_000_000) * cached_rate
        estimates.append(
            CostEstimate(
                model=model,
                input_per_million_usd=uncached_rate,
                cached_per_million_usd=cached_rate,
                per_1k_turns_uncached_usd=round(uncached_cost, 4),
                per_1k_turns_cached_usd=round(cached_cost, 4),
            )
        )
    return estimates
