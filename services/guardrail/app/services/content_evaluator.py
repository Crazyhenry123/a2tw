"""Content evaluator combining local rule engine + Bedrock Guardrails API."""

import logging
from typing import Any

from app.services.local_rule_engine import (
    LocalRuleEngine,
    ALL_PII_SUBTYPES,
    ALL_INJECTION_SUBTYPES,
)
from a2tw_common.clients.aws.bedrock_guardrails import BedrockGuardrailsClient

logger = logging.getLogger(__name__)


class ContentEvaluator:
    """Evaluate content safety using local rules AND Bedrock Guardrails.

    Two-layer evaluation:
        1. Local regex engine (fast, always available — PII + injection patterns)
        2. Bedrock Guardrails API (semantic, configurable — content filters,
           denied topics, contextual grounding, sensitive info)

    If Bedrock is disabled or fails, falls back to local-only.
    """

    def __init__(
        self,
        bedrock_region: str = "us-east-1",
        bedrock_endpoint_url: str | None = None,
        bedrock_enabled: bool = True,
    ):
        self.engine = LocalRuleEngine()
        self._bedrock_enabled = bedrock_enabled
        self._bedrock: BedrockGuardrailsClient | None = None
        if bedrock_enabled:
            try:
                self._bedrock = BedrockGuardrailsClient(
                    region=bedrock_region,
                    endpoint_url=bedrock_endpoint_url or None,
                )
            except Exception:
                logger.warning("Failed to create BedrockGuardrailsClient; using local-only", exc_info=True)

    async def evaluate(
        self,
        content: str,
        scope_type: str = "input",
        bedrock_guardrail_id: str | None = None,
        bedrock_guardrail_version: str = "DRAFT",
        enabled_pii: set[str] | frozenset[str] | None = None,
        enabled_injection: set[str] | frozenset[str] | None = None,
    ) -> dict:
        """Evaluate content for safety violations.

        Args:
            content: Text to evaluate.
            scope_type: "input" or "output".
            bedrock_guardrail_id: Optional Bedrock guardrail ID to apply.
            bedrock_guardrail_version: Guardrail version (default "DRAFT").
            enabled_pii: Which PII subtypes to check. ``None`` → none.
            enabled_injection: Which injection subtypes to check. ``None`` → none.

        Both allowlists default to ``None`` — callers that want local
        rules to fire MUST pass an explicit allowlist. The route handler
        resolves these from the workspace's attached guardrails so that
        the workspace config ends up driving what actually enforces.

        Returns:
            dict with safe, violations, processed_content, and bedrock_result.
        """
        violations: list[dict] = []

        # Layer 1: Local regex checks, scoped by the caller's allowlists.
        # Injection rules only apply to input; PII applies to both scopes.
        if scope_type in ("input", "both"):
            violations.extend(
                self.engine.check_injection(content, enabled_injection)
            )
        violations.extend(self.engine.check_pii(content, enabled_pii))

        # Layer 2: Bedrock Guardrails API (if enabled and guardrail ID provided)
        bedrock_result: dict[str, Any] | None = None
        if self._bedrock and bedrock_guardrail_id:
            try:
                br = await self._bedrock.evaluate(
                    guardrail_id=bedrock_guardrail_id,
                    guardrail_version=bedrock_guardrail_version,
                    content=content,
                    source=scope_type.upper() if scope_type in ("input", "output") else "INPUT",
                )
                bedrock_result = {
                    "action": br.action,
                    "safe": br.safe,
                    "violations": [
                        {"type": v.guardrail_type, "action": v.action, "details": v.details}
                        for v in br.violations
                    ],
                    "output_text": br.output_text,
                }
                # Merge Bedrock violations into the main list
                for v in br.violations:
                    violations.append({
                        "type": "bedrock_guardrail",
                        "subtype": v.guardrail_type,
                        "action": v.action,
                        "severity": "critical" if v.action == "BLOCKED" else "high",
                        "details": v.details,
                    })
            except Exception:
                logger.warning(
                    "Bedrock guardrail evaluation failed; using local-only result",
                    exc_info=True,
                )

        # Mask PII in processed output
        processed_content = content
        for v in violations:
            if v.get("type") == "pii" and "match" in v:
                processed_content = processed_content.replace(
                    v["match"], f"[REDACTED_{v['subtype'].upper()}]"
                )
        # If Bedrock returned masked output, prefer that
        if bedrock_result and bedrock_result.get("output_text"):
            processed_content = bedrock_result["output_text"]

        return {
            "safe": len(violations) == 0,
            "violations": violations,
            "processed_content": processed_content,
            "bedrock_result": bedrock_result,
        }

    async def scan_prompt(self, prompt: str) -> dict:
        """Scan a prompt for injection attacks and PII.

        Standalone scanner tool — runs the full rule set regardless of
        workspace config, because this endpoint is a manual security
        audit tool rather than live-traffic enforcement.

        Returns:
            dict with safe, findings, and risk_score.
        """
        findings = self.engine.check_all(
            prompt,
            enabled_pii=ALL_PII_SUBTYPES,
            enabled_injection=ALL_INJECTION_SUBTYPES,
        )

        risk_score = 0.0
        for f in findings:
            severity = f.get("severity", "medium")
            if severity == "critical":
                risk_score += 0.5
            elif severity == "high":
                risk_score += 0.3
            else:
                risk_score += 0.1
        risk_score = min(risk_score, 1.0)

        return {
            "safe": len(findings) == 0,
            "findings": findings,
            "risk_score": round(risk_score, 2),
        }

    # ── Bedrock Guardrail CRUD (delegates to client) ───────────────────

    async def create_bedrock_guardrail(self, **kwargs) -> str | None:
        """Create a guardrail in Bedrock. Returns Bedrock guardrail ID."""
        if not self._bedrock:
            return None
        return await self._bedrock.create_guardrail(**kwargs)

    async def delete_bedrock_guardrail(self, guardrail_id: str) -> None:
        if self._bedrock:
            await self._bedrock.delete_guardrail(guardrail_id)

    async def publish_bedrock_guardrail(self, guardrail_id: str, description: str = "") -> str | None:
        """Create a versioned snapshot. Returns version string."""
        if not self._bedrock:
            return None
        return await self._bedrock.create_guardrail_version(guardrail_id, description)

    async def list_bedrock_guardrails(self) -> list[dict]:
        if not self._bedrock:
            return []
        return await self._bedrock.list_guardrails()
