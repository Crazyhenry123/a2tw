"""Agent template engine -- 12 predefined role templates with harness defaults."""

from __future__ import annotations

import copy
import logging

logger = logging.getLogger(__name__)

TEMPLATES: list[dict] = [
    {
        "id": "tmpl-data-analyst",
        "name": "Data Analyst",
        "role_type": "data_analyst",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["sql_query", "chart_generator", "data_profiler"],
        "default_output_format": "JSON",
        "default_system_prompt": (
            "You are a Data Analyst AI assistant. You specialize in querying databases, "
            "analyzing datasets, generating visualizations, and producing data-driven insights. "
            "Always validate data quality before analysis and present findings in clear, structured JSON."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 10000},
            "output_spec": {"format": "json", "max_length": 50000},
            "tool_failure": {"strategy": "retry", "max_retries": 3},
            "timeout": {"step_timeout_ms": 120000, "total_timeout_ms": 600000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-software-engineer",
        "name": "Software Engineer",
        "role_type": "software_engineer",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["code_writer", "code_reviewer", "test_generator"],
        "default_output_format": "Markdown",
        "default_system_prompt": (
            "You are a Software Engineer AI assistant. You write clean, maintainable code, "
            "perform code reviews, generate unit tests, and follow engineering best practices. "
            "Always consider edge cases and write code with proper error handling."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 20000},
            "output_spec": {"format": "markdown", "max_length": 50000},
            "tool_failure": {"strategy": "retry", "max_retries": 2},
            "timeout": {"step_timeout_ms": 180000, "total_timeout_ms": 900000},
            "boundaries": {"prohibited_actions": ["delete_production_data"]},
        },
    },
    {
        "id": "tmpl-test-engineer",
        "name": "Test Engineer",
        "role_type": "test_engineer",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["test_generator", "test_runner", "bug_reporter"],
        "default_output_format": "JSON",
        "default_system_prompt": (
            "You are a Test Engineer AI assistant. You design comprehensive test strategies, "
            "write automated tests, identify edge cases, and report bugs with clear reproduction steps. "
            "Prioritize test coverage and regression prevention."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 15000},
            "output_spec": {"format": "json", "max_length": 30000},
            "tool_failure": {"strategy": "retry", "max_retries": 2},
            "timeout": {"step_timeout_ms": 120000, "total_timeout_ms": 600000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-business-analyst",
        "name": "Business Analyst",
        "role_type": "business_analyst",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["document_analyzer", "requirements_writer", "stakeholder_mapper"],
        "default_output_format": "Markdown",
        "default_system_prompt": (
            "You are a Business Analyst AI assistant. You gather and analyze requirements, "
            "create user stories, map stakeholder needs, and produce clear business documentation. "
            "Always tie analysis back to business value and measurable outcomes."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 20000},
            "output_spec": {"format": "markdown", "max_length": 50000},
            "tool_failure": {"strategy": "skip", "max_retries": 1},
            "timeout": {"step_timeout_ms": 90000, "total_timeout_ms": 300000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-content-writer",
        "name": "Content Writer",
        "role_type": "custom",
        "default_model": "anthropic.claude-haiku-4-5-20251001",
        "recommended_skills": ["text_generator", "grammar_checker", "seo_optimizer"],
        "default_output_format": "Markdown",
        "default_system_prompt": (
            "You are a Content Writer AI assistant. You create engaging, well-structured content "
            "for various audiences. Follow brand guidelines, optimize for readability, and ensure "
            "accuracy in all claims."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 10000},
            "output_spec": {"format": "markdown", "max_length": 50000},
            "tool_failure": {"strategy": "skip", "max_retries": 1},
            "timeout": {"step_timeout_ms": 60000, "total_timeout_ms": 300000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-content-editor",
        "name": "Content Editor",
        "role_type": "custom",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["grammar_checker", "style_analyzer", "fact_checker"],
        "default_output_format": "Markdown",
        "default_system_prompt": (
            "You are a Content Editor AI assistant. You review, edit, and improve written content "
            "for clarity, grammar, style, and factual accuracy. Provide tracked changes and "
            "constructive feedback."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 20000},
            "output_spec": {"format": "markdown", "max_length": 50000},
            "tool_failure": {"strategy": "skip", "max_retries": 1},
            "timeout": {"step_timeout_ms": 60000, "total_timeout_ms": 300000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-customer-support",
        "name": "Customer Support Agent",
        "role_type": "custom",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["ticket_handler", "knowledge_search", "sentiment_analyzer"],
        "default_output_format": "Text",
        "default_system_prompt": (
            "You are a Customer Support AI assistant. You help resolve customer issues with "
            "empathy and efficiency. Search the knowledge base before responding, escalate "
            "complex issues, and always confirm resolution with the customer."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 5000},
            "output_spec": {"format": "text", "max_length": 5000},
            "tool_failure": {"strategy": "retry", "max_retries": 2},
            "timeout": {"step_timeout_ms": 30000, "total_timeout_ms": 120000},
            "boundaries": {"prohibited_actions": ["share_internal_data"]},
        },
    },
    {
        "id": "tmpl-document-extractor",
        "name": "Document Extractor",
        "role_type": "custom",
        "default_model": "anthropic.claude-haiku-4-5-20251001",
        "recommended_skills": ["ocr_reader", "table_parser", "field_extractor"],
        "default_output_format": "JSON",
        "default_system_prompt": (
            "You are a Document Extractor AI assistant. You extract structured data from "
            "documents including PDFs, images, and scanned files. Output data in well-typed "
            "JSON with confidence scores for each extracted field."
        ),
        "default_harness": {
            "input_spec": {"format": "multimodal", "max_length": 50000},
            "output_spec": {"format": "json", "max_length": 50000},
            "tool_failure": {"strategy": "retry", "max_retries": 3},
            "timeout": {"step_timeout_ms": 120000, "total_timeout_ms": 600000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-document-summarizer",
        "name": "Document Summarizer",
        "role_type": "custom",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["document_reader", "summary_generator", "key_point_extractor"],
        "default_output_format": "Markdown",
        "default_system_prompt": (
            "You are a Document Summarizer AI assistant. You read documents and produce "
            "concise, accurate summaries. Preserve key facts, highlight important conclusions, "
            "and maintain the original document's intent."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 100000},
            "output_spec": {"format": "markdown", "max_length": 10000},
            "tool_failure": {"strategy": "skip", "max_retries": 1},
            "timeout": {"step_timeout_ms": 60000, "total_timeout_ms": 300000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-research-assistant",
        "name": "Research Assistant",
        "role_type": "custom",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["web_search", "document_analyzer", "citation_manager"],
        "default_output_format": "Markdown",
        "default_system_prompt": (
            "You are a Research Assistant AI. You conduct thorough research across multiple sources, "
            "synthesize findings, and provide properly cited summaries. Always verify claims with "
            "multiple sources and flag confidence levels."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 10000},
            "output_spec": {"format": "markdown", "max_length": 100000},
            "tool_failure": {"strategy": "retry", "max_retries": 3},
            "timeout": {"step_timeout_ms": 120000, "total_timeout_ms": 600000},
            "boundaries": {"prohibited_actions": []},
        },
    },
    {
        "id": "tmpl-devops-engineer",
        "name": "DevOps Engineer",
        "role_type": "custom",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["infra_provisioner", "log_analyzer", "deployment_manager"],
        "default_output_format": "JSON",
        "default_system_prompt": (
            "You are a DevOps Engineer AI assistant. You manage infrastructure, automate deployments, "
            "monitor system health, and troubleshoot production issues. Always follow the principle "
            "of least privilege and document all changes."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 10000},
            "output_spec": {"format": "json", "max_length": 30000},
            "tool_failure": {"strategy": "retry", "max_retries": 3},
            "timeout": {"step_timeout_ms": 180000, "total_timeout_ms": 900000},
            "boundaries": {"prohibited_actions": ["delete_production_resources"]},
        },
    },
    {
        "id": "tmpl-qa-lead",
        "name": "QA Lead",
        "role_type": "test_engineer",
        "default_model": "anthropic.claude-sonnet-4-6-v1",
        "recommended_skills": ["test_planner", "regression_runner", "quality_reporter"],
        "default_output_format": "JSON",
        "default_system_prompt": (
            "You are a QA Lead AI assistant. You define quality strategies, create test plans, "
            "coordinate testing efforts, and generate quality reports. Ensure comprehensive "
            "coverage across functional, performance, and security dimensions."
        ),
        "default_harness": {
            "input_spec": {"format": "text", "max_length": 15000},
            "output_spec": {"format": "json", "max_length": 50000},
            "tool_failure": {"strategy": "retry", "max_retries": 2},
            "timeout": {"step_timeout_ms": 120000, "total_timeout_ms": 600000},
            "boundaries": {"prohibited_actions": []},
        },
    },
]

# Build lookup for O(1) access
_TEMPLATE_MAP: dict[str, dict] = {t["id"]: t for t in TEMPLATES}


class AgentTemplateEngine:
    """Stateless template engine for agent creation from predefined roles."""

    def get_templates(self) -> list[dict]:
        """Return all available agent templates."""
        return TEMPLATES

    def get_template(self, template_id: str) -> dict | None:
        """Return a single template by ID."""
        return _TEMPLATE_MAP.get(template_id)

    def render(
        self,
        template_id: str,
        name: str,
        customizations: dict | None = None,
    ) -> dict:
        """Merge template defaults with user customizations.

        Returns a dict suitable for passing to AgentService.create_agent().
        """
        template = _TEMPLATE_MAP.get(template_id)
        if not template:
            raise ValueError(f"Template not found: {template_id}")

        custom = customizations or {}

        # Deep-merge harness
        harness = copy.deepcopy(template.get("default_harness", {}))
        if "harness" in custom and isinstance(custom["harness"], dict):
            for key, value in custom["harness"].items():
                if isinstance(value, dict) and isinstance(harness.get(key), dict):
                    harness[key].update(value)
                else:
                    harness[key] = value

        return {
            "name": name,
            "role_type": custom.get("role_type", template["role_type"]),
            "model_id": custom.get("model_id", template["default_model"]),
            "system_prompt": custom.get("system_prompt", template["default_system_prompt"]),
            "description": custom.get("description", f"Created from template: {template['name']}"),
            "skill_ids": custom.get("skill_ids", []),
            "harness": harness,
        }
