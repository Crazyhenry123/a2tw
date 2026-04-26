"""Claude model pricing — single source of truth.

Phase 5.2 doesn't enforce a budget cap (per the design checkpoint),
but it *does* track spend and emit a soft warning at $0.50 per repair
job. The cost tracker reads prices from here.

Prices are per 1M tokens, USD. Update when Anthropic changes them;
the `_SOFT_WARN_USD` threshold on the cost tracker lives separately.

Sources: Anthropic pricing page as of the Phase 0 pre-flight.
Cache reads/writes are priced relative to input — cache_write is
1.25× input, cache_read is 0.1× input.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPricing:
    """Per-1M-token prices in USD."""

    input_per_mtok: float
    output_per_mtok: float
    cache_write_per_mtok: float
    cache_read_per_mtok: float


# Claude Sonnet 4.6 — primary repair model
SONNET_4_6 = ModelPricing(
    input_per_mtok=3.0,
    output_per_mtok=15.0,
    cache_write_per_mtok=3.75,
    cache_read_per_mtok=0.30,
)

# Claude Opus 4.7 — plateau adjudicator (single escalation call)
OPUS_4_7 = ModelPricing(
    input_per_mtok=15.0,
    output_per_mtok=75.0,
    cache_write_per_mtok=18.75,
    cache_read_per_mtok=1.50,
)

# Lookup by the Bedrock model_id prefix that Strands emits.
_BY_PREFIX: tuple[tuple[str, ModelPricing], ...] = (
    # Match more specific prefixes first so "claude-sonnet-4-6" wins
    # over a future "claude-sonnet-4".
    ("claude-opus-4-7", OPUS_4_7),
    ("claude-sonnet-4-6", SONNET_4_6),
)


def price_for_model(model_id: str) -> ModelPricing | None:
    """Return pricing for a model id, or None if we don't know it.

    The caller logs a warning and uses $0 for unknown models — we
    never guess at prices.
    """
    mid = (model_id or "").lower()
    for prefix, pricing in _BY_PREFIX:
        if prefix in mid:
            return pricing
    return None


def compute_usd(usage: dict, pricing: ModelPricing) -> float:
    """Dollars spent on one model call.

    Expected keys on ``usage`` (matches Anthropic SDK's usage block):
      input_tokens, output_tokens, cache_creation_input_tokens,
      cache_read_input_tokens. Missing keys treated as 0.
    """
    return (
        usage.get("input_tokens", 0) * pricing.input_per_mtok
        + usage.get("output_tokens", 0) * pricing.output_per_mtok
        + usage.get("cache_creation_input_tokens", 0) * pricing.cache_write_per_mtok
        + usage.get("cache_read_input_tokens", 0) * pricing.cache_read_per_mtok
    ) / 1_000_000
