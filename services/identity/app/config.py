"""Identity Service configuration."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class IdentityConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="A2TW_")

    service_name: str = "identity-service"
    service_port: int = 8001
    environment: str = "local"
    log_level: str = "INFO"

    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "dev"
    pg_password: str = "devpassword"
    pg_database: str = "agent2theworld"

    redis_url: str = "redis://localhost:6379/0"

    default_role_name: str = "user"

    @property
    def pg_dsn(self) -> str:
        return (
            f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}"
            f"@{self.pg_host}:{self.pg_port}/{self.pg_database}"
        )


settings = IdentityConfig()
