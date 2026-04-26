"""Base class for AWS boto3 client wrappers with async support."""

from __future__ import annotations

import asyncio
import logging
from functools import partial
from typing import Any

import boto3
from botocore.config import Config

logger = logging.getLogger(__name__)

# Shared retry config for all AWS clients
_RETRY_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "adaptive"},
    connect_timeout=5,
    read_timeout=30,
)


class AWSClientBase:
    """Thin async wrapper around a boto3 client.

    All boto3 calls are synchronous; we offload them to a thread via
    ``asyncio.get_event_loop().run_in_executor``.

    If the boto3 service is unavailable (e.g. new AgentCore services not yet
    in the installed SDK), the client initializes in a degraded state and
    raises ``ServiceUnavailableError`` on any API call.
    """

    def __init__(
        self,
        service_name: str,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
    ) -> None:
        self._service_name = service_name
        self._region = region
        self._endpoint_url = endpoint_url
        self._client = None
        self._init_error: str | None = None
        try:
            self._client = self._create_client()
        except Exception as e:
            self._init_error = f"Service '{service_name}' unavailable: {e}"
            logger.warning("AWS client init failed for %s: %s", service_name, e)

    def _create_client(self):
        kwargs: dict[str, Any] = {
            "region_name": self._region,
            "config": _RETRY_CONFIG,
        }
        if self._endpoint_url:
            kwargs["endpoint_url"] = self._endpoint_url
        return boto3.client(self._service_name, **kwargs)

    async def _call(self, method: str, **kwargs) -> dict:
        """Run a boto3 method asynchronously in the default executor."""
        if self._client is None:
            raise RuntimeError(self._init_error or f"AWS client for '{self._service_name}' not initialized")
        loop = asyncio.get_running_loop()
        fn = getattr(self._client, method)
        result = await loop.run_in_executor(None, partial(fn, **kwargs))
        return result

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
