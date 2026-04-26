"""Guardrail Service configuration."""
from pydantic_settings import BaseSettings, SettingsConfigDict

class GuardrailConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2TW_")
    service_name: str = "guardrail-service"
    service_port: int = 8006
    environment: str = "local"
    log_level: str = "INFO"
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "dev"
    pg_password: str = "devpassword"
    pg_database: str = "agent2theworld"
    redis_url: str = "redis://localhost:6379/0"

    # Bedrock Guardrails
    bedrock_region: str = "us-east-1"
    bedrock_endpoint_url: str = ""  # empty = default AWS endpoint
    bedrock_guardrail_enabled: bool = True  # set False to use local-only evaluation

    @property
    def pg_dsn(self) -> str:
        return f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}@{self.pg_host}:{self.pg_port}/{self.pg_database}"

settings = GuardrailConfig()
