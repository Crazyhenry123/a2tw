"""Evaluation schemas."""

from typing import Any
from pydantic import BaseModel, model_validator


class EvaluateRequest(BaseModel):
    content: str
    scope_type: str = "input"
    bedrock_guardrail_id: str | None = None
    bedrock_guardrail_version: str = "DRAFT"
    agent_id: str | None = None  # for violation attribution
    # Scope local rule enforcement to whichever guardrails the workspace
    # has attached. Without one, local rules are silent — enforcement
    # follows configuration.
    workspace_id: str | None = None
    # Deployment-time safety probes and manual audit tools that want
    # the full baseline rule set set this to ``True``. Regular traffic
    # should leave it ``False`` and use ``workspace_id`` instead.
    scan_all_rules: bool = False

    @model_validator(mode="after")
    def _require_enforcement_scope(self) -> "EvaluateRequest":
        """At least one enforcement scope MUST be provided.

        Without any of ``workspace_id``, ``bedrock_guardrail_id``, or
        ``scan_all_rules``, the evaluator would silently return
        ``safe=True`` for everything — an unsafe default. Force callers
        to be explicit so a missing field becomes an obvious 422 rather
        than a hidden bypass.
        """
        if (
            not self.workspace_id
            and not self.bedrock_guardrail_id
            and not self.scan_all_rules
        ):
            raise ValueError(
                "evaluate requires one of: workspace_id (scope to attached "
                "guardrails), bedrock_guardrail_id (Bedrock-only), or "
                "scan_all_rules=true (full baseline scan)."
            )
        return self


class EvaluateResponse(BaseModel):
    safe: bool
    violations: list[dict[str, Any]]
    processed_content: str
    bedrock_result: dict[str, Any] | None = None


class PromptScanRequest(BaseModel):
    prompt: str


class PromptScanResponse(BaseModel):
    safe: bool
    findings: list[dict[str, Any]]
    risk_score: float
