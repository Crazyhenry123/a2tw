"""Core Domain Service configuration."""
from pydantic_settings import BaseSettings, SettingsConfigDict

class CoreDomainConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2TW_")
    service_name: str = "core-domain-service"
    service_port: int = 8003
    environment: str = "local"
    log_level: str = "INFO"
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "dev"
    pg_password: str = "devpassword"
    pg_database: str = "agent2theworld"
    redis_url: str = "redis://localhost:6379/0"
    credential_service_url: str = "http://localhost:8002"
    identity_service_url: str = "http://localhost:8001"

    aws_region: str = "us-east-1"
    agentcore_endpoint_url: str = ""
    agentcore_gateway_role_arn: str = ""

    # Comma-separated AWS account IDs allowed to host dept-tool Lambdas.
    # Empty = permissive (dev only). Production MUST set this.
    dept_tool_allowed_lambda_accounts: str = ""
    # Comma-separated S3 bucket-name prefixes allowed for dept-tool source
    # uploads. Empty = permissive. Production should set e.g.
    # "a2tw-dept-tools-,a2tw-dept-tools-prod-".
    dept_tool_allowed_s3_bucket_prefixes: str = ""

    @property
    def pg_dsn(self) -> str:
        return f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}@{self.pg_host}:{self.pg_port}/{self.pg_database}"

settings = CoreDomainConfig()
