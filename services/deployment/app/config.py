"""Deployment Service configuration."""
from pydantic_settings import BaseSettings, SettingsConfigDict

class DeploymentConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2TW_")
    service_name: str = "deployment-service"
    service_port: int = 8005
    environment: str = "local"
    log_level: str = "INFO"
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "dev"
    pg_password: str = "devpassword"
    pg_database: str = "agent2theworld"
    redis_url: str = "redis://localhost:6379/0"

    # Service discovery
    guardrail_service_url: str = "http://localhost:8006"

    # AWS Bedrock / AgentCore
    bedrock_region: str = "us-east-1"
    agentcore_endpoint_url: str = ""  # empty = default AWS endpoint
    deployment_artifacts_bucket: str = ""  # S3 bucket for agent code bundles
    deployment_packages_bucket: str = ""   # S3 bucket for reviewable packages; falls back to deployment_artifacts_bucket
    agentcore_role_arn: str = ""  # IAM role ARN for AgentCore runtimes

    # Tool-Lambda build pipeline (Phase 4 of dept-admin workstation)
    tool_lambda_codebuild_project: str = "a2tw-tool-lambda-build"
    # Execution role Lambda assumes at runtime. Scoped per-dept in Phase 5
    # security review (KMS + Secrets Manager narrow policies); for MVP dev
    # it's a single shared role.
    tool_lambda_execution_role_arn: str = ""
    # Where CodeBuild writes the built lambda.zip + function_arn.txt.
    tool_lambda_build_output_bucket: str = ""

    # Agent-runtime build pipeline — per-deployment arm64 bundle.
    # AgentCore does NOT pip-install on cold start, so we produce the
    # zip with deps vendored at build time (see spec 2026-04-28).
    agent_runtime_codebuild_project: str = "a2tw-agent-runtime-build"
    # S3 key prefix under deployment_artifacts_bucket where built
    # runtime bundles land. The orchestrator expects the key to be
    # f"{agent_runtime_bundles_prefix}/{deployment_id}.zip" so the
    # deploy step can reference it without listing S3.
    agent_runtime_bundles_prefix: str = "runtime-bundles"

    @property
    def pg_dsn(self) -> str:
        return f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}@{self.pg_host}:{self.pg_port}/{self.pg_database}"

    @property
    def packages_bucket(self) -> str:
        """Effective bucket for deployment packages (falls back to artifacts bucket)."""
        return self.deployment_packages_bucket or self.deployment_artifacts_bucket

settings = DeploymentConfig()
