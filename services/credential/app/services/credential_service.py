"""Credential CRUD with PostgreSQL persistence and mock encryption."""
import base64
import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class CredentialService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def store_credential(
        self, user_id: str, name: str, provider: str,
        access_key_id: str, secret_access_key: str, region: str,
    ) -> dict:
        payload = base64.b64encode(json.dumps({
            "access_key_id": access_key_id,
            "secret_access_key": secret_access_key,
        }).encode()).decode()

        masked = f"****{access_key_id[-4:]}" if len(access_key_id) >= 4 else "****"

        result = await self.session.execute(
            text(
                "INSERT INTO credentials.credential_profiles"
                " (user_id, name, provider, masked_key, region, encrypted_payload, status)"
                " VALUES (:uid, :name, :provider, :masked, :region, :payload, 'valid')"
                " ON CONFLICT (user_id, name) DO UPDATE SET"
                "  masked_key = EXCLUDED.masked_key,"
                "  region = EXCLUDED.region,"
                "  encrypted_payload = EXCLUDED.encrypted_payload,"
                "  updated_at = NOW()"
                " RETURNING id, user_id, name, provider, masked_key, region, status, created_at, updated_at"
            ),
            {
                "uid": user_id, "name": name, "provider": provider,
                "masked": masked, "region": region, "payload": payload,
            },
        )
        await self.session.commit()
        row = result.mappings().first()
        return _row_to_dict(row)

    async def list_credentials(self, user_id: str) -> list[dict]:
        result = await self.session.execute(
            text(
                "SELECT id, user_id, name, provider, masked_key, region, status, created_at, updated_at"
                " FROM credentials.credential_profiles"
                " WHERE user_id = :uid ORDER BY created_at DESC"
            ),
            {"uid": user_id},
        )
        return [_row_to_dict(r) for r in result.mappings()]

    async def get_credential(self, user_id: str, credential_id: str) -> dict | None:
        result = await self.session.execute(
            text(
                "SELECT id, user_id, name, provider, masked_key, region, status, created_at, updated_at"
                " FROM credentials.credential_profiles"
                " WHERE id = :cid AND user_id = :uid"
            ),
            {"cid": credential_id, "uid": user_id},
        )
        row = result.mappings().first()
        return _row_to_dict(row) if row else None

    async def delete_credential(self, user_id: str, credential_id: str) -> bool:
        result = await self.session.execute(
            text(
                "DELETE FROM credentials.credential_profiles"
                " WHERE id = :cid AND user_id = :uid RETURNING id"
            ),
            {"cid": credential_id, "uid": user_id},
        )
        await self.session.commit()
        return result.rowcount > 0

    async def validate_credential(self, credential_id: str) -> dict:
        return {"credential_id": credential_id, "valid": True, "message": "Credential validated (mock)"}

    async def get_decrypted_credentials(self, user_id: str) -> list[dict]:
        """Get all credentials for a user with decrypted access keys.

        Returns list of {access_key_id, secret_access_key, region, name}.
        Used internally for resource discovery — never expose to API.
        """
        result = await self.session.execute(
            text(
                "SELECT name, region, encrypted_payload"
                " FROM credentials.credential_profiles"
                " WHERE user_id = :uid AND status = 'valid'"
            ),
            {"uid": user_id},
        )
        creds = []
        for row in result.mappings():
            try:
                payload = json.loads(base64.b64decode(row["encrypted_payload"]).decode())
                creds.append({
                    "name": row["name"],
                    "region": row["region"],
                    "access_key_id": payload["access_key_id"],
                    "secret_access_key": payload["secret_access_key"],
                })
            except Exception:
                continue
        return creds


def _row_to_dict(row) -> dict:
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "name": row["name"],
        "provider": row["provider"],
        "masked_key": row["masked_key"],
        "region": row["region"],
        "status": row["status"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
