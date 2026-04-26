"""HTTP client for Identity Service internal endpoints."""

from __future__ import annotations

from .http_client import ServiceClient


class IdentityClient(ServiceClient):
    """Client for Identity Service authorization and quota checks."""

    async def authorize(
        self, user_id: str, resource: str, action: str
    ) -> bool:
        resp = await self.post(
            "/api/v1/internal/authorize",
            json={"user_id": user_id, "resource": resource, "action": action},
        )
        return resp.get("allowed", False)

    async def check_quota(
        self, user_id: str, resource_type: str
    ) -> dict:
        return await self.post(
            "/api/v1/internal/quota/check",
            json={"user_id": user_id, "resource_type": resource_type},
        )

    async def consume_quota(
        self, user_id: str, resource_type: str, amount: int = 1
    ) -> dict:
        return await self.post(
            "/api/v1/internal/quota/consume",
            json={
                "user_id": user_id,
                "resource_type": resource_type,
                "amount": amount,
            },
        )

    async def release_quota(
        self, user_id: str, resource_type: str, amount: int = 1
    ) -> dict:
        return await self.post(
            "/api/v1/internal/quota/release",
            json={
                "user_id": user_id,
                "resource_type": resource_type,
                "amount": amount,
            },
        )
