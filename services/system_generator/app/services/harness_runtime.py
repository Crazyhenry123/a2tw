"""Harness Runtime Engine — enforces agent harness rules at execution time.

Reads agents.agent_harnesses and applies:
  - Input validation (format, max_length, required_fields)
  - Output validation (format, max_length)
  - Timeout enforcement (step_timeout_ms, total_timeout_ms)
  - Tool failure handling (retry/skip/fallback with max_retries)
  - Boundary checks (prohibited_actions, resource_whitelist)
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DEFAULT_STEP_TIMEOUT_MS = 120_000   # 2 minutes
DEFAULT_TOTAL_TIMEOUT_MS = 600_000  # 10 minutes
DEFAULT_MAX_RETRIES = 2
DEFAULT_RETRY_INTERVAL_MS = 1000


@dataclass
class HarnessConfig:
    """Parsed agent harness configuration."""
    agent_id: str
    input_spec: dict = field(default_factory=dict)
    output_spec: dict = field(default_factory=dict)
    tool_failure: dict = field(default_factory=dict)
    timeout: dict = field(default_factory=dict)
    boundaries: dict = field(default_factory=dict)

    @property
    def step_timeout_ms(self) -> int:
        return self.timeout.get("step_timeout_ms", DEFAULT_STEP_TIMEOUT_MS)

    @property
    def total_timeout_ms(self) -> int:
        return self.timeout.get("total_timeout_ms", DEFAULT_TOTAL_TIMEOUT_MS)

    @property
    def max_retries(self) -> int:
        return self.tool_failure.get("max_retries", DEFAULT_MAX_RETRIES)

    @property
    def retry_interval_ms(self) -> int:
        return self.tool_failure.get("retry_interval_ms", DEFAULT_RETRY_INTERVAL_MS)

    @property
    def failure_strategy(self) -> str:
        return self.tool_failure.get("strategy", "skip")

    @property
    def prohibited_actions(self) -> list[str]:
        return self.boundaries.get("prohibited_actions", [])

    @property
    def resource_whitelist(self) -> list[str]:
        return self.boundaries.get("resource_whitelist", [])


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ToolFailureAction:
    action: str  # "retry", "skip", "fallback"
    retry_count: int = 0
    max_retries: int = 0
    should_retry: bool = False
    fallback_response: str | None = None


class HarnessRuntime:
    """Enforces agent harness rules during execution."""

    def __init__(self, session: AsyncSession, agent_id: str, session_id: str | None = None):
        self._session = session
        self._agent_id = agent_id
        self._session_id = session_id
        self._config: HarnessConfig | None = None
        self._session_start: float = time.monotonic()
        self._tool_retry_counts: dict[str, int] = {}  # tool_name -> retry count

    async def load_harness(self) -> HarnessConfig:
        """Load harness configuration from agents.agent_harnesses."""
        result = await self._session.execute(text(
            "SELECT input_spec, output_spec, tool_failure, timeout, boundaries"
            " FROM agents.agent_harnesses WHERE agent_id = :aid"
        ), {"aid": self._agent_id})
        row = result.mappings().first()

        if row:
            config = HarnessConfig(
                agent_id=self._agent_id,
                input_spec=row["input_spec"] if isinstance(row["input_spec"], dict) else {},
                output_spec=row["output_spec"] if isinstance(row["output_spec"], dict) else {},
                tool_failure=row["tool_failure"] if isinstance(row["tool_failure"], dict) else {},
                timeout=row["timeout"] if isinstance(row["timeout"], dict) else {},
                boundaries=row["boundaries"] if isinstance(row["boundaries"], dict) else {},
            )
        else:
            config = HarnessConfig(agent_id=self._agent_id)
            logger.info("No harness config for agent %s, using defaults", self._agent_id)

        self._config = config
        self._session_start = time.monotonic()
        return config

    async def validate_input(self, content: str) -> ValidationResult:
        """Validate input against input_spec."""
        if not self._config:
            await self.load_harness()
        config = self._config
        errors = []
        warnings = []
        spec = config.input_spec

        # Check format
        expected_format = spec.get("format")
        if expected_format == "json":
            try:
                json.loads(content)
            except (json.JSONDecodeError, TypeError):
                errors.append(f"Input must be valid JSON (format={expected_format})")

        # Check max_length
        max_length = spec.get("max_length")
        if max_length and len(content) > max_length:
            errors.append(f"Input exceeds max_length: {len(content)} > {max_length}")

        # Check required_fields (only for JSON inputs)
        required_fields = spec.get("required_fields", [])
        if required_fields and expected_format == "json":
            try:
                data = json.loads(content)
                if isinstance(data, dict):
                    for f in required_fields:
                        if f not in data:
                            errors.append(f"Missing required field: {f}")
            except (json.JSONDecodeError, TypeError):
                pass  # Already caught above

        return ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)

    async def validate_output(self, content: str) -> ValidationResult:
        """Validate output against output_spec."""
        if not self._config:
            await self.load_harness()
        config = self._config
        errors = []
        warnings = []
        spec = config.output_spec

        # Check format
        expected_format = spec.get("format")
        if expected_format == "json":
            try:
                json.loads(content)
            except (json.JSONDecodeError, TypeError):
                warnings.append(f"Output should be valid JSON (format={expected_format})")

        # Check max_length
        max_length = spec.get("max_length")
        if max_length and len(content) > max_length:
            warnings.append(f"Output exceeds max_length: {len(content)} > {max_length}")

        return ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)

    async def enforce_timeout(self, coro):
        """Wrap a coroutine with step timeout enforcement."""
        if not self._config:
            await self.load_harness()

        timeout_s = self._config.step_timeout_ms / 1000.0
        try:
            return await asyncio.wait_for(coro, timeout=timeout_s)
        except asyncio.TimeoutError:
            raise TimeoutError(
                f"Agent step timed out after {self._config.step_timeout_ms}ms"
            )

    def check_total_timeout(self) -> bool:
        """Check if total session timeout has been exceeded. Returns True if expired."""
        if not self._config:
            return False
        elapsed_ms = (time.monotonic() - self._session_start) * 1000
        return elapsed_ms > self._config.total_timeout_ms

    async def check_boundaries(self, tool_name: str) -> tuple[bool, str | None]:
        """Check if a tool call is allowed by agent boundaries.

        Returns (allowed, reason). If not allowed, reason explains why.
        """
        if not self._config:
            await self.load_harness()

        # Check prohibited actions
        prohibited = self._config.prohibited_actions
        if prohibited and tool_name in prohibited:
            return False, f"Tool '{tool_name}' is in prohibited_actions"

        # Check resource whitelist (if set, tool must be in list)
        whitelist = self._config.resource_whitelist
        if whitelist and tool_name not in whitelist:
            return False, f"Tool '{tool_name}' not in resource_whitelist"

        return True, None

    async def handle_tool_failure(self, tool_name: str, error: Exception) -> ToolFailureAction:
        """Determine what to do when a tool call fails."""
        if not self._config:
            await self.load_harness()

        current_retries = self._tool_retry_counts.get(tool_name, 0)
        max_retries = self._config.max_retries
        strategy = self._config.failure_strategy

        action = ToolFailureAction(
            action=strategy,
            retry_count=current_retries,
            max_retries=max_retries,
        )

        if strategy == "retry" and current_retries < max_retries:
            self._tool_retry_counts[tool_name] = current_retries + 1
            action.should_retry = True
            action.action = "retry"
        elif strategy == "skip" or current_retries >= max_retries:
            action.action = "skip"
            action.should_retry = False
        elif strategy == "fallback":
            action.action = "fallback"
            action.should_retry = False
            action.fallback_response = f"Tool '{tool_name}' is temporarily unavailable."

        # Record tool failure in session budget
        if self._session_id:
            try:
                await self._session.execute(text(
                    "UPDATE harness.session_budgets"
                    " SET tool_failures = tool_failures + 1"
                    " WHERE session_id = :sid"
                ), {"sid": self._session_id})
                await self._session.commit()
            except Exception:
                logger.warning("Failed to increment tool_failures for session %s", self._session_id)

        logger.info(
            "Tool failure for '%s': strategy=%s retry=%d/%d action=%s",
            tool_name, strategy, current_retries, max_retries, action.action,
        )
        return action

    def is_high_risk_tool(self, tool_name: str) -> bool:
        """Check if a tool is in the resource_whitelist (considered high-risk, checkpoint before calling)."""
        if not self._config:
            return False
        return tool_name in self._config.resource_whitelist
