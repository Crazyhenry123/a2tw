"""Unit tests for HarnessRuntime — input/output validation, boundaries, timeouts, tool failures."""

import json
import time

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from services.system_generator.app.services.harness_runtime import (
    HarnessRuntime,
    HarnessConfig,
    ValidationResult,
    ToolFailureAction,
    DEFAULT_STEP_TIMEOUT_MS,
    DEFAULT_TOTAL_TIMEOUT_MS,
)


def _make_mock_session(harness_row: dict | None = None):
    """Build an AsyncSession mock that returns the given harness row."""
    mock_session = AsyncMock()
    mock_result = MagicMock()

    if harness_row is not None:
        mock_result.mappings.return_value.first.return_value = harness_row
    else:
        mock_result.mappings.return_value.first.return_value = None

    mock_session.execute = AsyncMock(return_value=mock_result)
    return mock_session


SAMPLE_HARNESS_ROW = {
    "input_spec": {"format": "json", "max_length": 100, "required_fields": ["query"]},
    "output_spec": {"format": "json", "max_length": 5000},
    "tool_failure": {"strategy": "retry", "max_retries": 3, "retry_interval_ms": 1000},
    "timeout": {"step_timeout_ms": 5000, "total_timeout_ms": 30000},
    "boundaries": {
        "prohibited_actions": ["delete_db"],
        "resource_whitelist": ["read_file", "write_file"],
    },
}


class TestHarnessRuntimeValidateInput:

    @pytest.mark.asyncio
    async def test_valid_text_input(self):
        """Plain text input with no format requirement passes validation."""
        row = {**SAMPLE_HARNESS_ROW, "input_spec": {"format": "text", "max_length": 500}}
        session = _make_mock_session(row)
        runtime = HarnessRuntime(session, agent_id="a1")

        result = await runtime.validate_input("Hello, world!")

        assert result.valid is True
        assert result.errors == []

    @pytest.mark.asyncio
    async def test_json_format_required_but_invalid_json(self):
        """When input_spec requires JSON but content is not valid JSON, errors are returned."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        result = await runtime.validate_input("this is not json")

        assert result.valid is False
        assert any("JSON" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_max_length_exceeded(self):
        """Input longer than max_length produces an error."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        long_content = json.dumps({"query": "x" * 200})  # exceeds max_length=100
        result = await runtime.validate_input(long_content)

        assert result.valid is False
        assert any("max_length" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_missing_required_fields(self):
        """JSON input missing required_fields produces errors."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        # Valid JSON, but missing the "query" field
        content = json.dumps({"other_field": "value"})
        result = await runtime.validate_input(content)

        assert result.valid is False
        assert any("query" in e for e in result.errors)


class TestHarnessRuntimeValidateOutput:

    @pytest.mark.asyncio
    async def test_output_max_length_exceeded_is_warning_not_error(self):
        """Output exceeding max_length produces a warning but is still valid."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        long_output = "x" * 6000  # exceeds output_spec max_length=5000
        result = await runtime.validate_output(long_output)

        assert result.valid is True
        assert any("max_length" in w for w in result.warnings)


class TestHarnessRuntimeBoundaries:

    @pytest.mark.asyncio
    async def test_prohibited_tool_denied(self):
        """A tool in prohibited_actions is rejected."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        allowed, reason = await runtime.check_boundaries("delete_db")

        assert allowed is False
        assert "prohibited" in reason.lower()

    @pytest.mark.asyncio
    async def test_allowed_tool_passes(self):
        """A tool in the resource_whitelist (and not prohibited) passes."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        allowed, reason = await runtime.check_boundaries("read_file")

        assert allowed is True
        assert reason is None


class TestHarnessRuntimeToolFailure:

    @pytest.mark.asyncio
    async def test_retry_strategy_with_retries_remaining(self):
        """With retry strategy and retries remaining, should_retry is True."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        action = await runtime.handle_tool_failure("some_tool", RuntimeError("boom"))

        assert action.should_retry is True
        assert action.action == "retry"
        assert action.max_retries == 3

    @pytest.mark.asyncio
    async def test_retry_exhausted_skips(self):
        """When all retries are used up, action becomes skip."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        # Exhaust retries
        for _ in range(3):
            await runtime.handle_tool_failure("some_tool", RuntimeError("boom"))

        # The 4th call should be exhausted
        action = await runtime.handle_tool_failure("some_tool", RuntimeError("boom"))

        assert action.should_retry is False
        assert action.action == "skip"


class TestHarnessRuntimeTimeout:

    def test_check_total_timeout_after_timeout_exceeded(self):
        """check_total_timeout returns True when total_timeout_ms is exceeded."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        # Manually set config and pretend session started long ago
        runtime._config = HarnessConfig(
            agent_id="a1",
            timeout={"total_timeout_ms": 1000},  # 1 second
        )
        runtime._session_start = time.monotonic() - 2  # 2 seconds ago

        assert runtime.check_total_timeout() is True

    def test_check_total_timeout_not_exceeded(self):
        """check_total_timeout returns False when within timeout window."""
        session = _make_mock_session(SAMPLE_HARNESS_ROW)
        runtime = HarnessRuntime(session, agent_id="a1")

        runtime._config = HarnessConfig(
            agent_id="a1",
            timeout={"total_timeout_ms": 600_000},  # 10 minutes
        )
        runtime._session_start = time.monotonic()

        assert runtime.check_total_timeout() is False
