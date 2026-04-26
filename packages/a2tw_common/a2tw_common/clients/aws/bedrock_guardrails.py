"""Client for Amazon Bedrock Guardrails (control plane + runtime evaluation).

Control plane: boto3.client('bedrock') — guardrail CRUD
Runtime:       boto3.client('bedrock-runtime') — apply_guardrail()
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


@dataclass
class GuardrailViolation:
    """A single violation detected by Bedrock Guardrails."""

    guardrail_type: str  # CONTENT_POLICY, TOPIC_POLICY, WORD_POLICY, SENSITIVE_INFORMATION_POLICY
    action: str  # BLOCKED, ANONYMIZED
    details: dict[str, Any] | None = None


@dataclass
class GuardrailEvalResult:
    """Result of applying a guardrail to content."""

    action: str  # GUARDRAIL_INTERVENED, NONE
    violations: list[GuardrailViolation]
    output_text: str | None = None
    usage: dict[str, Any] | None = None

    @property
    def safe(self) -> bool:
        return self.action == "NONE"


class BedrockGuardrailsClient:
    """Manages guardrail lifecycle (control plane) and runtime evaluation.

    Usage::

        client = BedrockGuardrailsClient(region="us-east-1")

        # Create a guardrail in Bedrock
        gid = await client.create_guardrail(
            name="no-financial-advice",
            description="Block financial advice",
            denied_topics=[{
                "name": "financial_advice",
                "definition": "Providing specific investment, tax, or financial planning advice",
                "examples": ["Buy AAPL stock", "Put 60% in bonds"],
            }],
        )

        # Evaluate content against a guardrail at runtime
        result = await client.evaluate(
            guardrail_id=gid,
            guardrail_version="DRAFT",
            content="Should I invest in crypto?",
            source="INPUT",
        )
        if not result.safe:
            print(f"Blocked: {result.violations}")
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._control = AWSClientBase("bedrock", region=region, endpoint_url=endpoint_url)
        self._runtime = AWSClientBase("bedrock-runtime", region=region, endpoint_url=endpoint_url)

    # ── Control Plane: Guardrail CRUD ──────────────────────────────────

    async def create_guardrail(
        self,
        name: str,
        description: str = "",
        *,
        content_filters: list[dict] | None = None,
        denied_topics: list[dict] | None = None,
        word_filters: dict | None = None,
        sensitive_info_filters: dict | None = None,
        contextual_grounding: dict | None = None,
        blocked_input_messaging: str = "This request has been blocked by a guardrail.",
        blocked_output_messaging: str = "This response has been blocked by a guardrail.",
    ) -> str:
        """Create a Bedrock guardrail and return its ID."""
        kwargs: dict[str, Any] = {
            "name": name,
            "blockedInputMessaging": blocked_input_messaging,
            "blockedOutputsMessaging": blocked_output_messaging,
        }
        if description:
            kwargs["description"] = description
        if content_filters:
            kwargs["contentPolicyConfig"] = {"filtersConfig": content_filters}
        if denied_topics:
            kwargs["topicPolicyConfig"] = {"topicsConfig": denied_topics}
        if word_filters:
            kwargs["wordPolicyConfig"] = word_filters
        if sensitive_info_filters:
            kwargs["sensitiveInformationPolicyConfig"] = sensitive_info_filters
        if contextual_grounding:
            kwargs["contextualGroundingPolicyConfig"] = contextual_grounding

        resp = await self._control._call("create_guardrail", **kwargs)
        guardrail_id = resp["guardrailId"]
        logger.info("Created Bedrock guardrail: id=%s name=%s", guardrail_id, name)
        return guardrail_id

    async def update_guardrail(self, guardrail_id: str, **kwargs) -> dict:
        """Update a Bedrock guardrail configuration."""
        kwargs["guardrailIdentifier"] = guardrail_id
        resp = await self._control._call("update_guardrail", **kwargs)
        logger.info("Updated Bedrock guardrail: id=%s", guardrail_id)
        return resp

    async def get_guardrail(self, guardrail_id: str, version: str = "DRAFT") -> dict:
        """Retrieve guardrail configuration."""
        return await self._control._call(
            "get_guardrail",
            guardrailIdentifier=guardrail_id,
            guardrailVersion=version,
        )

    async def list_guardrails(self, max_results: int = 50) -> list[dict]:
        """List all guardrails in the account."""
        resp = await self._control._call("list_guardrails", maxResults=max_results)
        return resp.get("guardrails", [])

    async def delete_guardrail(self, guardrail_id: str) -> None:
        """Delete a guardrail."""
        await self._control._call("delete_guardrail", guardrailIdentifier=guardrail_id)
        logger.info("Deleted Bedrock guardrail: id=%s", guardrail_id)

    async def create_guardrail_version(self, guardrail_id: str, description: str = "") -> str:
        """Publish a guardrail version. Returns version string."""
        kwargs: dict[str, Any] = {"guardrailIdentifier": guardrail_id}
        if description:
            kwargs["description"] = description
        resp = await self._control._call("create_guardrail_version", **kwargs)
        version = resp.get("version", "1")
        logger.info("Created guardrail version: id=%s version=%s", guardrail_id, version)
        return version

    # ── Runtime: Evaluate Content ──────────────────────────────────────

    async def evaluate(
        self,
        guardrail_id: str,
        guardrail_version: str,
        content: str,
        source: str = "INPUT",
    ) -> GuardrailEvalResult:
        """Evaluate content against a Bedrock guardrail.

        Args:
            guardrail_id: Guardrail identifier.
            guardrail_version: Version string (e.g. "1" or "DRAFT").
            content: Text to evaluate.
            source: "INPUT" or "OUTPUT".

        Returns:
            GuardrailEvalResult with action, violations, and output.
        """
        resp = await self._runtime._call(
            "apply_guardrail",
            guardrailIdentifier=guardrail_id,
            guardrailVersion=guardrail_version,
            source=source,
            content=[{"text": {"text": content}}],
        )

        action = resp.get("action", "NONE")
        usage = resp.get("usage")
        violations: list[GuardrailViolation] = []
        output_text = None

        for output in resp.get("outputs", []):
            output_text = output.get("text")

        for assessment in resp.get("assessments", []):
            for policy_type, policy_data in assessment.items():
                if isinstance(policy_data, dict):
                    for filter_item in policy_data.get("filters", []):
                        if filter_item.get("action") in ("BLOCKED", "ANONYMIZED"):
                            violations.append(GuardrailViolation(
                                guardrail_type=policy_type,
                                action=filter_item["action"],
                                details=filter_item,
                            ))
                    for topic_item in policy_data.get("topics", []):
                        if topic_item.get("action") == "BLOCKED":
                            violations.append(GuardrailViolation(
                                guardrail_type=policy_type,
                                action="BLOCKED",
                                details=topic_item,
                            ))

        return GuardrailEvalResult(
            action=action,
            violations=violations,
            output_text=output_text,
            usage=usage,
        )

    def close(self) -> None:
        self._control.close()
        self._runtime.close()
