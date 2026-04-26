"""Database configuration using pydantic-settings.

Supports three profiles (local, staging, production) with environment-variable
overrides.  Connection strings for Aurora PostgreSQL enforce SSL in non-local
profiles.
"""

from __future__ import annotations

import enum
import logging
from functools import cached_property

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Environment(str, enum.Enum):
    LOCAL = "local"
    STAGING = "staging"
    PRODUCTION = "production"


class PostgresConfig(BaseSettings):
    """PostgreSQL / Aurora connection settings."""

    model_config = SettingsConfigDict(env_prefix="PG_")

    host: str = "localhost"
    port: int = 5432
    user: str = "a2tw"
    password: str = "a2tw_local"
    database: str = "a2tw_local"
    pool_size: int = 10
    max_overflow: int = 20
    pool_timeout: int = 30
    pool_recycle: int = 1800
    echo: bool = False
    ssl_mode: str = "prefer"

    def dsn(self, *, environment: Environment) -> str:
        """Build an asyncpg DSN, enforcing SSL in non-local environments."""
        base = (
            f"postgresql+asyncpg://{self.user}:{self.password}"
            f"@{self.host}:{self.port}/{self.database}"
        )
        if environment is not Environment.LOCAL:
            return f"{base}?ssl=require"
        return base


class DynamoDBConfig(BaseSettings):
    """DynamoDB connection settings."""

    model_config = SettingsConfigDict(env_prefix="DYNAMO_")

    endpoint_url: str | None = "http://localhost:8000"
    region: str = "us-east-1"
    table_prefix: str = "a2tw-local"


class RedisConfig(BaseSettings):
    """Redis / ElastiCache connection settings."""

    model_config = SettingsConfigDict(env_prefix="REDIS_")

    url: str = "redis://localhost:6379/0"
    max_connections: int = 50
    decode_responses: bool = True
    socket_timeout: float = 5.0
    socket_connect_timeout: float = 5.0


class S3Config(BaseSettings):
    """S3 connection settings."""

    model_config = SettingsConfigDict(env_prefix="S3_")

    endpoint_url: str | None = "http://localhost:4566"
    region: str = "us-east-1"


class DatabaseConfig(BaseSettings):
    """Top-level database configuration aggregating all store configs.

    Environment variables:
        A2TW_ENV  -- one of local | staging | production (default: local)

    Each sub-config can be overridden via its own prefix (PG_, DYNAMO_,
    REDIS_, S3_).
    """

    model_config = SettingsConfigDict(env_prefix="A2TW_")

    env: Environment = Field(default=Environment.LOCAL, alias="A2TW_ENV")

    postgres: PostgresConfig = Field(default_factory=PostgresConfig)
    dynamodb: DynamoDBConfig = Field(default_factory=DynamoDBConfig)
    redis: RedisConfig = Field(default_factory=RedisConfig)
    s3: S3Config = Field(default_factory=S3Config)

    # Schema names mirroring 24-schema-migration-strategy.md
    pg_schemas: list[str] = Field(
        default=[
            "identity",
            "agents",
            "skills",
            "mobs",
            "workspaces",
            "generator",
            "guardrails",
            "knowledge",
            "governance",
        ],
    )

    @model_validator(mode="after")
    def _apply_profile_defaults(self) -> "DatabaseConfig":
        """Override sub-config defaults based on the active profile."""
        if self.env is Environment.STAGING:
            if self.dynamodb.endpoint_url == "http://localhost:8000":
                self.dynamodb.endpoint_url = None  # use default AWS endpoint
            if self.s3.endpoint_url == "http://localhost:4566":
                self.s3.endpoint_url = None
            if self.dynamodb.table_prefix == "a2tw-local":
                self.dynamodb.table_prefix = "a2tw-staging"
        elif self.env is Environment.PRODUCTION:
            if self.dynamodb.endpoint_url == "http://localhost:8000":
                self.dynamodb.endpoint_url = None
            if self.s3.endpoint_url == "http://localhost:4566":
                self.s3.endpoint_url = None
            if self.dynamodb.table_prefix == "a2tw-local":
                self.dynamodb.table_prefix = "a2tw-prod"
            self.postgres.ssl_mode = "require"
            self.postgres.echo = False
        return self

    @cached_property
    def pg_dsn(self) -> str:
        """Convenience accessor for the full PostgreSQL DSN."""
        return self.postgres.dsn(environment=self.env)
