"""Authentication service -- dev login and session management."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


class AuthService:
    def __init__(self, session: AsyncSession, redis_client: aioredis.Redis) -> None:
        self.session = session
        self.redis = redis_client

    async def dev_login(
        self,
        email: str,
        display_name: str = "",
        department: str = "General",
        job_title: str = "",
    ) -> dict:
        """Dev-mode login: create or find user, create session."""
        # Check if user exists
        result = await self.session.execute(
            text(
                "SELECT u.id, u.email, u.display_name, u.department, u.job_title,"
                " u.status, u.cognito_sub, r.name as role_name, r.level as role_level"
                " FROM identity.users u JOIN identity.roles r ON u.role_id = r.id"
                " WHERE u.email = :email"
            ),
            {"email": email},
        )
        row = result.mappings().first()

        if row:
            user_data = dict(row)
            # Update fields if changed
            updates = {}
            if department and department != user_data["department"]:
                updates["department"] = department
            if job_title and job_title != user_data["job_title"]:
                updates["job_title"] = job_title
            if display_name and display_name != user_data["display_name"]:
                updates["display_name"] = display_name

            if updates:
                set_clause = ", ".join(f"{k} = :{k}" for k in updates)
                await self.session.execute(
                    text(
                        f"UPDATE identity.users SET {set_clause}, updated_at = NOW()"
                        " WHERE id = :uid"
                    ),
                    {**updates, "uid": str(user_data["id"])},
                )
                await self.session.commit()
                user_data.update(updates)
        else:
            # Create new user with default 'user' role
            result = await self.session.execute(
                text("SELECT id FROM identity.roles WHERE name = 'user'")
            )
            role_id = result.scalar()
            if not role_id:
                raise ValueError("Default 'user' role not found. Run seed data first.")

            user_id = uuid.uuid4()
            cognito_sub = f"dev-{uuid.uuid4().hex[:12]}"
            dn = display_name or email.split("@")[0]

            # Resolve or auto-create department
            dept_id = None
            if department:
                dept_r = await self.session.execute(
                    text("SELECT id FROM identity.departments WHERE name = :name"),
                    {"name": department},
                )
                dept_id = dept_r.scalar()
                if not dept_id:
                    dept_r2 = await self.session.execute(
                        text(
                            "INSERT INTO identity.departments (name)"
                            " VALUES (:name)"
                            " ON CONFLICT (name) DO UPDATE SET name = :name"
                            " RETURNING id"
                        ),
                        {"name": department},
                    )
                    dept_id = dept_r2.scalar()

            await self.session.execute(
                text(
                    "INSERT INTO identity.users"
                    " (id, cognito_sub, email, display_name, department, department_id,"
                    "  job_title, role_id, status)"
                    " VALUES (:id, :sub, :email, :dn, :dept, :dept_id, :title, :role_id, 'active')"
                ),
                {
                    "id": str(user_id),
                    "sub": cognito_sub,
                    "email": email,
                    "dn": dn,
                    "dept": department,
                    "dept_id": str(dept_id) if dept_id else None,
                    "title": job_title,
                    "role_id": str(role_id),
                },
            )
            await self.session.commit()

            user_data = {
                "id": user_id,
                "email": email,
                "display_name": dn,
                "department": department,
                "job_title": job_title,
                "role_name": "user",
                "role_level": 2,
            }
            logger.info("Created new user: %s (%s)", email, user_id)

        # Create session in Redis
        session_id = str(uuid.uuid4())
        session_data = {
            "user_id": str(user_data["id"]),
            "email": user_data["email"],
            "role_name": user_data["role_name"],
            "role_level": str(user_data["role_level"]),
        }
        await self.redis.hset(f"a2tw:sess:data:{session_id}", mapping=session_data)
        await self.redis.expire(f"a2tw:sess:data:{session_id}", 86400)
        await self.redis.sadd(
            f"a2tw:sess:user:{user_data['id']}", session_id
        )
        await self.redis.expire(f"a2tw:sess:user:{user_data['id']}", 86400)

        return {
            "user_id": str(user_data["id"]),
            "email": user_data["email"],
            "display_name": user_data.get("display_name", ""),
            "department": user_data.get("department", ""),
            "job_title": user_data.get("job_title", ""),
            "role": user_data["role_name"],
            "role_level": int(user_data["role_level"]),
            "session_id": session_id,
        }

    async def logout(self, session_id: str) -> bool:
        """Remove session from Redis."""
        session_data = await self.redis.hgetall(f"a2tw:sess:data:{session_id}")
        if session_data:
            user_id = session_data.get("user_id")
            await self.redis.delete(f"a2tw:sess:data:{session_id}")
            if user_id:
                await self.redis.srem(f"a2tw:sess:user:{user_id}", session_id)
            return True
        return False
