"""Credential Service configuration."""
from pydantic_settings import BaseSettings, SettingsConfigDict

class CredentialConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2TW_")
    service_name: str = "credential-service"
    service_port: int = 8002
    environment: str = "local"
    log_level: str = "INFO"
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "dev"
    pg_password: str = "devpassword"
    pg_database: str = "agent2theworld"
    redis_url: str = "redis://localhost:6379/0"
    localstack_endpoint: str = "http://localhost:4566"

    # Bedrock
    bedrock_region: str = "us-east-1"
    bedrock_endpoint_url: str = ""  # empty = default AWS endpoint
    bedrock_catalog_live: bool = True  # set False to use static fallback only

    @property
    def pg_dsn(self) -> str:
        return f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}@{self.pg_host}:{self.pg_port}/{self.pg_database}"

settings = CredentialConfig()
