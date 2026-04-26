"""Client for Amazon Bedrock AgentCore Evaluations.

Control plane: create/manage evaluators and online evaluation configs.
Data plane:    run evaluations.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


@dataclass
class EvalResult:
    """Result of a single evaluation run."""

    scores: dict[str, float]
    details: dict[str, Any]


class AgentCoreEvaluationsClient:
    """Manage evaluators and run evaluations for deployed agent systems.

    Usage::

        client = AgentCoreEvaluationsClient(region="us-east-1")

        # Create an evaluator (safety, correctness, etc.)
        evaluator_id = await client.create_evaluator(
            name="safety-eval",
            evaluator_type="SAFETY",
        )

        # Create online eval config for continuous monitoring
        config_id = await client.create_online_eval_config(
            name="prod-monitoring",
            evaluator_ids=[evaluator_id],
            sample_rate=0.1,
        )

        # Run a one-off evaluation
        result = await client.evaluate(
            input_text="...",
            output_text="...",
        )
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._control = AWSClientBase(
            "bedrock-agentcore-control", region=region, endpoint_url=endpoint_url,
        )
        self._data = AWSClientBase(
            "bedrock-agentcore", region=region, endpoint_url=endpoint_url,
        )

    # ── Evaluator Management (control plane) ───────────────────────────

    async def create_evaluator(self, name: str, **kwargs) -> str:
        """Create an evaluator. Returns evaluator ID."""
        kwargs["name"] = name
        resp = await self._control._call("create_evaluator", **kwargs)
        evaluator_id = resp["evaluatorId"]
        logger.info("Created evaluator: id=%s name=%s", evaluator_id, name)
        return evaluator_id

    async def get_evaluator(self, evaluator_id: str) -> dict:
        return await self._control._call("get_evaluator", evaluatorId=evaluator_id)

    async def update_evaluator(self, evaluator_id: str, **kwargs) -> dict:
        kwargs["evaluatorId"] = evaluator_id
        return await self._control._call("update_evaluator", **kwargs)

    async def delete_evaluator(self, evaluator_id: str) -> None:
        await self._control._call("delete_evaluator", evaluatorId=evaluator_id)
        logger.info("Deleted evaluator: id=%s", evaluator_id)

    async def list_evaluators(self, max_results: int = 50) -> list[dict]:
        resp = await self._control._call("list_evaluators", maxResults=max_results)
        return resp.get("evaluators", [])

    # ── Online Evaluation Config ───────────────────────────────────────

    async def create_online_eval_config(self, name: str, **kwargs) -> str:
        """Create continuous evaluation config. Returns config ID."""
        kwargs["name"] = name
        resp = await self._control._call("create_online_evaluation_config", **kwargs)
        config_id = resp["onlineEvaluationConfigId"]
        logger.info("Created online eval config: id=%s name=%s", config_id, name)
        return config_id

    async def get_online_eval_config(self, config_id: str) -> dict:
        return await self._control._call(
            "get_online_evaluation_config", onlineEvaluationConfigId=config_id,
        )

    async def update_online_eval_config(self, config_id: str, **kwargs) -> dict:
        kwargs["onlineEvaluationConfigId"] = config_id
        return await self._control._call("update_online_evaluation_config", **kwargs)

    async def delete_online_eval_config(self, config_id: str) -> None:
        await self._control._call(
            "delete_online_evaluation_config", onlineEvaluationConfigId=config_id,
        )

    async def list_online_eval_configs(self, max_results: int = 50) -> list[dict]:
        resp = await self._control._call(
            "list_online_evaluation_configs", maxResults=max_results,
        )
        return resp.get("onlineEvaluationConfigs", [])

    # ── Run Evaluation (data plane) ────────────────────────────────────

    async def evaluate(self, **kwargs) -> dict:
        """Run a one-off evaluation against content.

        Pass evaluation-specific parameters as kwargs per AWS API docs.
        """
        return await self._data._call("evaluate", **kwargs)

    def close(self) -> None:
        self._control.close()
        self._data.close()
