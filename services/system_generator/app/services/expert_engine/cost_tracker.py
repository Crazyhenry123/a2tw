"""Cost tracker for one repair job.

Accumulates token usage across every model call in a job. Emits a
soft warning (logger + boolean flag on the outcome) when spend
crosses the threshold; does NOT halt the loop — per the Phase 5.2
design decision, budget caps are deferred.

Usage:

    tracker = CostTracker()
    tracker.record(usage=usage_block, model_id="claude-sonnet-4-6-...")
    ...
    report = tracker.report()
    # {"input_tokens": ..., "output_tokens": ...,
    #  "cache_read_tokens": ..., "cache_write_tokens": ...,
    #  "usd": 0.42, "cost_warning": False}
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.services.expert_engine.pricing import compute_usd, price_for_model

logger = logging.getLogger(__name__)

# Soft threshold; see Q3 in the Phase 5.2 design checkpoint. We emit
# a warning (log + flag on the report) once crossed, but we do not
# halt. Raise/lower here and the tracker picks it up.
_SOFT_WARN_USD = 0.50


@dataclass
class CostTracker:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    usd: float = 0.0
    _warned: bool = field(default=False, repr=False)

    def record(self, *, usage: dict, model_id: str) -> None:
        """Accumulate one model call's usage + cost.

        ``usage`` mirrors the Anthropic SDK's usage block. Unknown
        fields are skipped; unknown models log a warning and cost
        contribution is zero (better than guessing prices).
        """
        self.input_tokens += usage.get("input_tokens", 0) or 0
        self.output_tokens += usage.get("output_tokens", 0) or 0
        self.cache_read_tokens += usage.get("cache_read_input_tokens", 0) or 0
        self.cache_write_tokens += usage.get("cache_creation_input_tokens", 0) or 0

        pricing = price_for_model(model_id)
        if pricing is None:
            logger.warning(
                "CostTracker: unknown model %r — cost contribution counted as $0",
                model_id,
            )
            return
        self.usd += compute_usd(usage, pricing)
        self._maybe_warn()

    def _maybe_warn(self) -> None:
        if not self._warned and self.usd >= _SOFT_WARN_USD:
            logger.warning(
                "Repair-job spend crossed soft warning threshold: "
                "$%.2f (warn=%.2f)",
                self.usd, _SOFT_WARN_USD,
            )
            self._warned = True

    @property
    def cost_warning(self) -> bool:
        return self._warned

    def report(self) -> dict:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "usd": round(self.usd, 4),
            "cost_warning": self._warned,
        }
