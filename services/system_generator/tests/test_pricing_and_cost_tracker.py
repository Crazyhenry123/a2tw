"""Unit tests for pricing + cost_tracker.

Small, standalone — exercise the two independent pieces the harness
depends on without touching the loop itself.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.expert_engine import pricing
from app.services.expert_engine.cost_tracker import CostTracker
from app.services.expert_engine.personas.package_repair import _extract_usage


# ── pricing.price_for_model ─────────────────────────────────────


def test_price_for_sonnet():
    p = pricing.price_for_model("us.anthropic.claude-sonnet-4-6-v1")
    assert p is pricing.SONNET_4_6


def test_price_for_opus():
    p = pricing.price_for_model("us.anthropic.claude-opus-4-7-v1")
    assert p is pricing.OPUS_4_7


def test_price_for_unknown_returns_none():
    assert pricing.price_for_model("anthropic.haiku-4-0-v1") is None
    assert pricing.price_for_model("") is None
    assert pricing.price_for_model(None) is None  # type: ignore[arg-type]


# ── pricing.compute_usd ─────────────────────────────────────────


def test_compute_usd_sums_all_token_classes():
    usage = {
        "input_tokens": 1_000_000,           # 1M  -> $3
        "output_tokens": 1_000_000,          # 1M  -> $15
        "cache_creation_input_tokens": 1_000_000,  # 1M -> $3.75
        "cache_read_input_tokens": 1_000_000,      # 1M -> $0.30
    }
    usd = pricing.compute_usd(usage, pricing.SONNET_4_6)
    assert usd == pytest.approx(3.0 + 15.0 + 3.75 + 0.30)


def test_compute_usd_missing_fields_are_zero():
    usage = {"input_tokens": 500_000}
    usd = pricing.compute_usd(usage, pricing.SONNET_4_6)
    assert usd == pytest.approx(1.5)  # 0.5M * $3/Mtok


# ── CostTracker ─────────────────────────────────────────────────


def test_cost_tracker_accumulates_across_calls():
    t = CostTracker()
    t.record(
        usage={"input_tokens": 1_000_000, "output_tokens": 0,
               "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        model_id="claude-sonnet-4-6",
    )
    t.record(
        usage={"input_tokens": 1_000_000, "output_tokens": 0,
               "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        model_id="claude-sonnet-4-6",
    )
    assert t.input_tokens == 2_000_000
    assert t.usd == pytest.approx(6.0)  # 2 calls × 1M × $3


def test_cost_tracker_warning_flag_fires_once(caplog):
    t = CostTracker()
    caplog.set_level(logging.WARNING)
    # First call: just above the $0.50 threshold with Sonnet.
    t.record(
        usage={"input_tokens": 180_000, "output_tokens": 0,
               "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        model_id="claude-sonnet-4-6",
    )
    assert t.cost_warning is True
    first_warn_count = sum(
        1 for r in caplog.records if "soft warning" in r.message
    )
    assert first_warn_count == 1

    # Second expensive call: no second log (flag already set).
    t.record(
        usage={"input_tokens": 180_000, "output_tokens": 0,
               "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        model_id="claude-sonnet-4-6",
    )
    second_warn_count = sum(
        1 for r in caplog.records if "soft warning" in r.message
    )
    assert second_warn_count == 1, "warning should fire only once per job"


def test_cost_tracker_unknown_model_counts_zero_dollars(caplog):
    t = CostTracker()
    caplog.set_level(logging.WARNING)
    t.record(
        usage={"input_tokens": 1_000_000, "output_tokens": 0,
               "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        model_id="haiku-future",
    )
    assert t.input_tokens == 1_000_000    # tokens still recorded
    assert t.usd == 0.0                     # but cost is not guessed
    assert any("unknown model" in r.message for r in caplog.records)


# ── _extract_usage shape-tolerance ───────────────────────────────
#
# Prod bug caught in the first repair smoke test: every completed
# iteration reported usd=0 because Strands emits Bedrock camelCase
# keys (``inputTokens``, ``outputTokens``, etc.) on
# ``AgentResult.metrics.accumulated_usage`` but ``_extract_usage`` was
# only reading Anthropic-SDK snake_case. Lock both shapes here so we
# never regress past this again.


class _FakeMetrics:
    """Stands in for Strands' EventLoopMetrics without pulling the SDK
    in. Holds an ``accumulated_usage`` attribute that behaves like the
    TypedDict Strands actually passes."""

    def __init__(self, accumulated_usage):
        self.accumulated_usage = accumulated_usage


class _FakeResult:
    def __init__(self, metrics=None, usage=None):
        self.metrics = metrics
        self.usage = usage


def test_extract_usage_reads_bedrock_camelcase_shape():
    """Strands v1.x emits this exact shape on .metrics.accumulated_usage."""
    result = _FakeResult(metrics=_FakeMetrics({
        "inputTokens": 1234,
        "outputTokens": 567,
        "cacheReadInputTokens": 100,
        "cacheWriteInputTokens": 50,
    }))
    usage = _extract_usage(result)
    assert usage == {
        "input_tokens": 1234,
        "output_tokens": 567,
        "cache_read_input_tokens": 100,
        "cache_creation_input_tokens": 50,
    }


def test_extract_usage_reads_anthropic_snake_case_shape():
    """Fallback path for older Strands or direct Anthropic SDK results."""
    result = _FakeResult(usage={
        "input_tokens": 10,
        "output_tokens": 20,
        "cache_creation_input_tokens": 5,
        "cache_read_input_tokens": 2,
    })
    usage = _extract_usage(result)
    assert usage == {
        "input_tokens": 10,
        "output_tokens": 20,
        "cache_creation_input_tokens": 5,
        "cache_read_input_tokens": 2,
    }


def test_extract_usage_flows_into_cost_tracker_for_real_cost():
    """Regression: combine _extract_usage + CostTracker end-to-end and
    confirm the integer dollars come out non-zero on a realistic
    Strands result (this is what was broken in the dev smoke test)."""
    result = _FakeResult(metrics=_FakeMetrics({
        "inputTokens": 1_000_000,
        "outputTokens": 0,
        "cacheReadInputTokens": 0,
        "cacheWriteInputTokens": 0,
    }))
    usage = _extract_usage(result)
    assert usage is not None

    t = CostTracker()
    t.record(usage=usage, model_id="us.anthropic.claude-sonnet-4-6")
    assert t.input_tokens == 1_000_000
    assert t.usd == pytest.approx(3.0)  # 1M input tokens at $3/Mtok


def test_extract_usage_returns_none_when_absent():
    assert _extract_usage(None) is None
    assert _extract_usage(_FakeResult()) is None


def test_cost_tracker_report_shape():
    t = CostTracker()
    t.record(
        usage={"input_tokens": 100, "output_tokens": 50,
               "cache_creation_input_tokens": 10, "cache_read_input_tokens": 5},
        model_id="claude-sonnet-4-6",
    )
    r = t.report()
    assert set(r) == {
        "input_tokens", "output_tokens",
        "cache_read_tokens", "cache_write_tokens",
        "usd", "cost_warning",
    }
    assert r["input_tokens"] == 100
    assert r["output_tokens"] == 50
    assert r["cache_write_tokens"] == 10
    assert r["cache_read_tokens"] == 5
    assert r["usd"] >= 0
    assert r["cost_warning"] is False
