"""Base async HTTP client for inter-service communication."""

from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)


class ServiceClient:
    """Base HTTP client for calling other services."""

    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
            )
        return self._client

    async def get(self, path: str, **kwargs) -> dict:
        client = await self._ensure_client()
        resp = await client.get(path, **kwargs)
        resp.raise_for_status()
        return resp.json()

    async def post(self, path: str, **kwargs) -> dict:
        client = await self._ensure_client()
        resp = await client.post(path, **kwargs)
        resp.raise_for_status()
        return resp.json()

    async def patch(self, path: str, **kwargs) -> dict:
        client = await self._ensure_client()
        resp = await client.patch(path, **kwargs)
        resp.raise_for_status()
        return resp.json()

    async def delete(self, path: str, **kwargs) -> int:
        client = await self._ensure_client()
        resp = await client.delete(path, **kwargs)
        resp.raise_for_status()
        return resp.status_code

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None
