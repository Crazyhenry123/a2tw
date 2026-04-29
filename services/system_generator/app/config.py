"""System Generator Service configuration."""
from pydantic_settings import BaseSettings, SettingsConfigDict

class SystemGeneratorConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2TW_")
    service_name: str = "system-generator-service"
    service_port: int = 8004
    environment: str = "local"
    log_level: str = "INFO"
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "dev"
    pg_password: str = "devpassword"
    pg_database: str = "agent2theworld"
    redis_url: str = "redis://localhost:6379/0"
    core_domain_service_url: str = "http://localhost:8003"
    credential_service_url: str = "http://localhost:8002"
    guardrail_service_url: str = "http://localhost:8006"
    # Phase 5.1: package-repair persona tools reach into the deployment
    # service for inspect/rebuild. In ECS the value is overridden to
    # the internal service DNS.
    deployment_service_url: str = "http://localhost:8005"
    # Phase 5.1c: the repair agent's escalate_to_admin tool POSTs to
    # audit-governance when it hits an unfixable finding (unauthorized
    # skill, dept_unknown, etc.).
    audit_governance_service_url: str = "http://localhost:8008"
    bedrock_region: str = "us-east-1"
    default_model_id: str = "us.anthropic.claude-opus-4-6-v1"
    # Tool Coding Agent (Phase 3 of dept-admin workstation).
    # Workspace bucket holds per-session S3 prefixes (tool-coder/<session_id>/)
    # and committed artifacts (tool-artifacts/<artifact_id>/source.zip). Falls
    # back to the deployment artifacts bucket for dev convenience.
    tool_coder_bucket: str = ""
    deployment_artifacts_bucket: str = ""

    @property
    def pg_dsn(self) -> str:
        return f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}@{self.pg_host}:{self.pg_port}/{self.pg_database}"

settings = SystemGeneratorConfig()
