"""Base service configuration shared by all services."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseServiceConfig(BaseSettings):
    """Base config every service extends."""

    model_config = SettingsConfigDict(env_prefix="A2TW_")

    service_name: str = "unknown"
    service_port: int = 8000
    environment: str = "local"
    log_level: str = "INFO"

    # PostgreSQL
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "dev"
    pg_password: str = "devpassword"
    pg_database: str = "agent2theworld"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # DynamoDB
    dynamo_endpoint: str = "http://localhost:8000"
    dynamo_region: str = "us-east-1"
    dynamo_table_prefix: str = "a2tw-local"

    # S3 / LocalStack
    s3_endpoint: str = "http://localhost:4566"
    s3_region: str = "us-east-1"

    # AWS Bedrock / AgentCore
    bedrock_region: str = "us-east-1"
    bedrock_endpoint_url: str = ""  # empty = use default AWS endpoint
    agentcore_endpoint_url: str = ""  # empty = use default AWS endpoint

    # Service discovery
    identity_service_url: str = "http://localhost:8001"
    credential_service_url: str = "http://localhost:8002"
    core_domain_service_url: str = "http://localhost:8003"
    system_generator_service_url: str = "http://localhost:8004"
    deployment_service_url: str = "http://localhost:8005"
    guardrail_service_url: str = "http://localhost:8006"
    observability_service_url: str = "http://localhost:8007"
    audit_service_url: str = "http://localhost:8008"

    @property
    def pg_dsn(self) -> str:
        return (
            f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}"
            f"@{self.pg_host}:{self.pg_port}/{self.pg_database}"
        )
