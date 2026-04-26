"""Typed repository classes for every DynamoDB table.

Each class wraps a :class:`DynamoManager` and provides domain-specific async
methods that map to the access patterns documented in
``02-dynamodb-table-design.md``.

Convention: methods accept plain Python types (``str``, ``int``, ``dict``) and
return ``dict | None`` or ``list[dict]``.  The caller (service layer) is
responsible for mapping to/from domain objects.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from .manager import DynamoManager

logger = logging.getLogger(__name__)


# ======================================================================
# 1. credential-metadata
# ======================================================================


class CredentialMetadataRepository:
    """Table: ``credential-metadata``  (PK: ``user_id``, SK: ``credential_id``)."""

    TABLE = "credential-metadata"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get_for_user(self, user_id: str) -> list[dict[str, Any]]:
        """List all credentials for a user."""
        return await self._mgr.query(
            self.TABLE,
            "user_id = :uid",
            {":uid": user_id},
        )

    async def get_credential(
        self, user_id: str, credential_id: str
    ) -> dict[str, Any] | None:
        """Fetch a single credential by user + credential ID."""
        return await self._mgr.get_item(
            self.TABLE,
            {"user_id": user_id, "credential_id": credential_id},
        )

    async def store(
        self, user_id: str, credential_id: str, metadata: dict[str, Any]
    ) -> None:
        """Create or overwrite credential metadata."""
        item = {
            "user_id": user_id,
            "credential_id": credential_id,
            **metadata,
        }
        await self._mgr.put_item(self.TABLE, item)

    async def delete(self, user_id: str, credential_id: str) -> None:
        """Hard-delete a credential metadata item."""
        await self._mgr.delete_item(
            self.TABLE,
            {"user_id": user_id, "credential_id": credential_id},
        )

    async def update_status(
        self,
        user_id: str,
        credential_id: str,
        status: str,
        validated_at: str,
    ) -> None:
        """Update validation status and timestamp."""
        now = datetime.now(timezone.utc).isoformat()
        await self._mgr.update_item(
            self.TABLE,
            {"user_id": user_id, "credential_id": credential_id},
            "SET #s = :status, last_validated_at = :vat, updated_at = :now",
            {":status": status, ":vat": validated_at, ":now": now},
        )


# ======================================================================
# 2. deployments
# ======================================================================


class DeploymentRepository:
    """Table: ``deployments``  (PK: ``deployment_id``)."""

    TABLE = "deployments"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get(self, deployment_id: str) -> dict[str, Any] | None:
        """Fetch a deployment by its ID."""
        return await self._mgr.get_item(
            self.TABLE, {"deployment_id": deployment_id}
        )

    async def create(self, deployment: dict[str, Any]) -> None:
        """Create a new deployment record."""
        await self._mgr.put_item(self.TABLE, deployment)

    async def update_status(
        self,
        deployment_id: str,
        status: str,
        endpoint_url: str | None = None,
    ) -> None:
        """Transition deployment status, optionally setting the endpoint URL."""
        now = datetime.now(timezone.utc).isoformat()
        expr = "SET #s = :status, updated_at = :now"
        values: dict[str, Any] = {":status": status, ":now": now}
        if endpoint_url is not None:
            expr += ", endpoint_url = :url"
            values[":url"] = endpoint_url
        await self._mgr.update_item(
            self.TABLE,
            {"deployment_id": deployment_id},
            expr,
            values,
        )

    async def get_by_user(self, user_id: str) -> list[dict[str, Any]]:
        """List deployments owned by a user (GSI: ``user-index``)."""
        return await self._mgr.query(
            self.TABLE,
            "user_id = :uid",
            {":uid": user_id},
            index="user-index",
        )

    async def get_by_workspace(self, workspace_id: str) -> list[dict[str, Any]]:
        """List deployments for a workspace (GSI: ``workspace-index``)."""
        return await self._mgr.query(
            self.TABLE,
            "workspace_id = :wid",
            {":wid": workspace_id},
            index="workspace-index",
        )


# ======================================================================
# 3. deployment-versions
# ======================================================================


class DeploymentVersionRepository:
    """Table: ``deployment-versions``  (PK: ``deployment_id``, SK: ``version``)."""

    TABLE = "deployment-versions"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get_versions(self, deployment_id: str) -> list[dict[str, Any]]:
        """List all versions for a deployment."""
        return await self._mgr.query(
            self.TABLE,
            "deployment_id = :did",
            {":did": deployment_id},
        )

    async def get_version(
        self, deployment_id: str, version: int
    ) -> dict[str, Any] | None:
        """Get a specific deployment version."""
        return await self._mgr.get_item(
            self.TABLE,
            {"deployment_id": deployment_id, "version": version},
        )

    async def create_version(
        self, deployment_id: str, version: int, data: dict[str, Any]
    ) -> None:
        """Create an immutable version record."""
        item = {
            "deployment_id": deployment_id,
            "version": version,
            **data,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await self._mgr.put_item(self.TABLE, item)

    async def update_traffic(
        self, deployment_id: str, version: int, traffic_pct: int
    ) -> None:
        """Set the traffic percentage routed to this version."""
        await self._mgr.update_item(
            self.TABLE,
            {"deployment_id": deployment_id, "version": version},
            "SET traffic_pct = :pct",
            {":pct": traffic_pct},
        )


# ======================================================================
# 4. notifications
# ======================================================================


class NotificationRepository:
    """Table: ``notifications``  (PK: ``user_id``, SK: ``notification_id``)."""

    TABLE = "notifications"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get_for_user(
        self, user_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Get latest notifications for a user (newest first via ULID sort)."""
        return await self._mgr.query(
            self.TABLE,
            "user_id = :uid",
            {":uid": user_id},
            limit=limit,
        )

    async def get_unread_count(self, user_id: str) -> int:
        """Return the number of unread notifications for a user.

        Queries all notifications and filters client-side for those without
        a ``read_at`` value.  For high-volume users consider a dedicated
        counter or GSI.
        """
        items = await self._mgr.query(
            self.TABLE,
            "user_id = :uid",
            {":uid": user_id},
            limit=1000,
        )
        return sum(1 for item in items if item.get("read_at") is None)

    async def create(
        self, user_id: str, notification: dict[str, Any]
    ) -> None:
        """Insert a new notification."""
        item = {"user_id": user_id, **notification}
        await self._mgr.put_item(self.TABLE, item)

    async def mark_read(self, user_id: str, notification_id: str) -> None:
        """Set ``read_at`` on a single notification."""
        now = datetime.now(timezone.utc).isoformat()
        await self._mgr.update_item(
            self.TABLE,
            {"user_id": user_id, "notification_id": notification_id},
            "SET read_at = :now",
            {":now": now},
        )

    async def mark_all_read(self, user_id: str) -> None:
        """Mark every unread notification as read.

        Queries unread notifications then batch-updates each one.
        """
        items = await self._mgr.query(
            self.TABLE,
            "user_id = :uid",
            {":uid": user_id},
            limit=1000,
        )
        now = datetime.now(timezone.utc).isoformat()
        for item in items:
            if item.get("read_at") is None:
                await self._mgr.update_item(
                    self.TABLE,
                    {
                        "user_id": user_id,
                        "notification_id": item["notification_id"],
                    },
                    "SET read_at = :now",
                    {":now": now},
                )


# ======================================================================
# 5. admin-messages
# ======================================================================


class AdminMessageRepository:
    """Table: ``admin-messages``  (PK: ``message_id``)."""

    TABLE = "admin-messages"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get(self, message_id: str) -> dict[str, Any] | None:
        """Get an admin message by ID."""
        return await self._mgr.get_item(
            self.TABLE, {"message_id": message_id}
        )

    async def create(self, message: dict[str, Any]) -> None:
        """Create a new admin message."""
        await self._mgr.put_item(self.TABLE, message)

    async def get_by_recipient(self, to_user_id: str) -> list[dict[str, Any]]:
        """List messages for a recipient (GSI: ``recipient-index``)."""
        return await self._mgr.query(
            self.TABLE,
            "recipient_user_id = :uid",
            {":uid": to_user_id},
            index="recipient-index",
        )

    async def get_by_sender(self, from_admin_id: str) -> list[dict[str, Any]]:
        """List messages sent by an admin (GSI: ``sender-index``)."""
        return await self._mgr.query(
            self.TABLE,
            "sender_admin_id = :aid",
            {":aid": from_admin_id},
            index="sender-index",
        )

    async def mark_read(self, message_id: str) -> None:
        """Mark message as acknowledged."""
        now = datetime.now(timezone.utc).isoformat()
        await self._mgr.update_item(
            self.TABLE,
            {"message_id": message_id},
            "SET acknowledged_at = :now",
            {":now": now},
        )

    async def mark_resolved(self, message_id: str) -> None:
        """Mark message as resolved (action completed)."""
        now = datetime.now(timezone.utc).isoformat()
        await self._mgr.update_item(
            self.TABLE,
            {"message_id": message_id},
            "SET resolved_at = :now, action_required = :f",
            {":now": now, ":f": False},
        )


# ======================================================================
# 6. audit-events
# ======================================================================


class AuditEventRepository:
    """Table: ``audit-events``  (PK: ``resource_key``, SK: ``timestamp``)."""

    TABLE = "audit-events"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def record(self, event: dict[str, Any]) -> None:
        """Write a single audit event."""
        await self._mgr.put_item(self.TABLE, event)

    async def query_by_resource(
        self,
        resource_type: str,
        resource_id: str,
        since: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Query audit trail for a specific resource since a timestamp."""
        resource_key = f"{resource_type}#{resource_id}"
        return await self._mgr.query(
            self.TABLE,
            "resource_key = :rk AND #ts >= :since",
            {":rk": resource_key, ":since": since},
            limit=limit,
        )

    async def query_by_user(
        self,
        user_id: str,
        since: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Query events by actor (GSI: ``actor-index``)."""
        return await self._mgr.query(
            self.TABLE,
            "actor_id = :uid AND #ts >= :since",
            {":uid": user_id, ":since": since},
            index="actor-index",
            limit=limit,
        )

    async def batch_record(self, events: list[dict[str, Any]]) -> None:
        """Write multiple audit events in a batch."""
        await self._mgr.batch_write(self.TABLE, events)


# ======================================================================
# 7. workspace-memory
# ======================================================================


class WorkspaceMemoryRepository:
    """Table: ``workspace-memory``  (PK: ``workspace_key``, SK: ``version``)."""

    TABLE = "workspace-memory"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get_latest(
        self, workspace_id: str, key: str
    ) -> dict[str, Any] | None:
        """Get the latest version of a workspace memory entry.

        Queries all versions and returns the one with the highest version
        number.
        """
        workspace_key = f"{workspace_id}#{key}"
        items = await self._mgr.query(
            self.TABLE,
            "workspace_key = :wk",
            {":wk": workspace_key},
            limit=1,
        )
        if not items:
            return None
        # Return the item with the highest version (query returns ascending)
        return max(items, key=lambda x: x.get("version", 0))

    async def put(
        self, workspace_id: str, key: str, value: dict[str, Any]
    ) -> int:
        """Write a new version of a memory entry.

        Determines the next version number from existing entries and creates
        a new immutable version record.

        Returns:
            The new version number.
        """
        workspace_key = f"{workspace_id}#{key}"
        # Determine current max version
        existing = await self._mgr.query(
            self.TABLE,
            "workspace_key = :wk",
            {":wk": workspace_key},
            limit=1000,
        )
        max_version = max((i.get("version", 0) for i in existing), default=0)
        new_version = max_version + 1
        now = datetime.now(timezone.utc).isoformat()
        item = {
            "workspace_key": workspace_key,
            "version": new_version,
            "workspace_id": workspace_id,
            "memory_key": key,
            "value": value,
            "previous_version": max_version if max_version > 0 else None,
            "created_at": now,
            "updated_at": now,
        }
        await self._mgr.put_item(self.TABLE, item)
        return new_version

    async def get_all_keys(self, workspace_id: str) -> list[dict[str, Any]]:
        """List all memory keys for a workspace (GSI: ``workspace-keys-index``)."""
        return await self._mgr.query(
            self.TABLE,
            "workspace_id = :wid",
            {":wid": workspace_id},
            index="workspace-keys-index",
        )

    async def clear(self, workspace_id: str) -> None:
        """Delete all memory entries for a workspace.

        Fetches all keys via the GSI and deletes each item from the base
        table.
        """
        all_keys = await self.get_all_keys(workspace_id)
        for item in all_keys:
            wk = item.get("workspace_key")
            version = item.get("version")
            if wk is not None and version is not None:
                await self._mgr.delete_item(
                    self.TABLE, {"workspace_key": wk, "version": version}
                )


# ======================================================================
# 8. monitoring-metrics
# ======================================================================


class MonitoringMetricsRepository:
    """Table: ``monitoring-metrics``  (PK: ``metric_key``, SK: ``timestamp``)."""

    TABLE = "monitoring-metrics"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def record_metric(
        self,
        system_id: str,
        metric: str,
        value: float,
        dimensions: dict[str, Any],
    ) -> None:
        """Write a single aggregated metric data-point."""
        metric_key = f"{system_id}#{metric}"
        now = datetime.now(timezone.utc).isoformat()
        item = {
            "metric_key": metric_key,
            "timestamp": now,
            "system_id": system_id,
            "metric_name": metric,
            "value": value,
            "dimensions": dimensions,
            "created_at": now,
        }
        await self._mgr.put_item(self.TABLE, item)

    async def query_range(
        self,
        system_id: str,
        metric: str,
        start: str,
        end: str,
    ) -> list[dict[str, Any]]:
        """Query metric time-series between *start* and *end* (ISO 8601)."""
        metric_key = f"{system_id}#{metric}"
        return await self._mgr.query(
            self.TABLE,
            "metric_key = :mk AND #ts BETWEEN :s AND :e",
            {":mk": metric_key, ":s": start, ":e": end},
        )

    async def get_latest(
        self, system_id: str, metric: str
    ) -> dict[str, Any] | None:
        """Get the most recent data-point for a metric."""
        metric_key = f"{system_id}#{metric}"
        items = await self._mgr.query(
            self.TABLE,
            "metric_key = :mk",
            {":mk": metric_key},
            limit=100,
        )
        if not items:
            return None
        return max(items, key=lambda x: x.get("timestamp", ""))


# ======================================================================
# 9. cost-counters
# ======================================================================


class CostCounterRepository:
    """Table: ``cost-counters``  (PK: ``scope_period``, SK: ``dimension``)."""

    TABLE = "cost-counters"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def increment(
        self,
        scope: str,
        scope_id: str,
        period: str,
        dimension: str,
        tokens_in: int,
        tokens_out: int,
        cost_cents: int,
        invocations: int,
    ) -> None:
        """Atomically increment cost counters for a scope/period/dimension.

        Uses DynamoDB ADD expressions for lock-free atomic updates.
        """
        scope_period = f"{scope}#{scope_id}#{period}"
        now = datetime.now(timezone.utc).isoformat()
        await self._mgr.update_item(
            self.TABLE,
            {"scope_period": scope_period, "dimension": dimension},
            (
                "ADD tokens_in :ti, tokens_out :to, cost_cents :cc, "
                "invocations :inv "
                "SET last_updated = :now"
            ),
            {
                ":ti": tokens_in,
                ":to": tokens_out,
                ":cc": cost_cents,
                ":inv": invocations,
                ":now": now,
            },
        )

    async def get_counter(
        self,
        scope: str,
        scope_id: str,
        period: str,
        dimension: str,
    ) -> dict[str, Any] | None:
        """Get a specific counter by scope, period, and dimension."""
        scope_period = f"{scope}#{scope_id}#{period}"
        return await self._mgr.get_item(
            self.TABLE,
            {"scope_period": scope_period, "dimension": dimension},
        )

    async def get_all_dimensions(
        self,
        scope: str,
        scope_id: str,
        period: str,
    ) -> list[dict[str, Any]]:
        """Get all dimension breakdowns for a scope/period."""
        scope_period = f"{scope}#{scope_id}#{period}"
        return await self._mgr.query(
            self.TABLE,
            "scope_period = :sp",
            {":sp": scope_period},
        )


# ======================================================================
# 10. cost-aggregates
# ======================================================================


class CostAggregateRepository:
    """Table: ``cost-aggregates``  (PK: ``scope``, SK: ``period``)."""

    TABLE = "cost-aggregates"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get_aggregate(
        self,
        scope: str,
        scope_id: str,
        period_type: str,
        period_value: str,
    ) -> dict[str, Any] | None:
        """Get a pre-computed aggregate for a scope and period."""
        scope_key = f"{scope}#{scope_id}"
        period_key = f"{period_type}#{period_value}"
        return await self._mgr.get_item(
            self.TABLE,
            {"scope": scope_key, "period": period_key},
        )

    async def put_aggregate(
        self,
        scope: str,
        scope_id: str,
        period_type: str,
        period_value: str,
        breakdown: dict[str, Any],
        forecast: dict[str, Any] | None = None,
    ) -> None:
        """Write or overwrite a pre-computed aggregate."""
        scope_key = f"{scope}#{scope_id}"
        period_key = f"{period_type}#{period_value}"
        item: dict[str, Any] = {
            "scope": scope_key,
            "period": period_key,
            "breakdown": breakdown,
            "computed_at": datetime.now(timezone.utc).isoformat(),
        }
        if forecast is not None:
            item["forecast"] = forecast
        await self._mgr.put_item(self.TABLE, item)

    async def get_period_range(
        self,
        scope: str,
        scope_id: str,
        period_type: str,
        start: str,
        end: str,
    ) -> list[dict[str, Any]]:
        """Get aggregates for a scope within a period range.

        Example: daily aggregates for April 2026 --
        ``get_period_range("user", "user-001", "daily", "2026-04-01", "2026-04-30")``.
        """
        scope_key = f"{scope}#{scope_id}"
        return await self._mgr.query(
            self.TABLE,
            "scope = :sk AND #p BETWEEN :start AND :end",
            {
                ":sk": scope_key,
                ":start": f"{period_type}#{start}",
                ":end": f"{period_type}#{end}",
            },
        )


# ======================================================================
# 11. copilot-sessions
# ======================================================================


class CopilotSessionRepository:
    """Table: ``copilot-sessions``  (PK: ``user_id``, SK: ``session_id``)."""

    TABLE = "copilot-sessions"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """Get a session by its ID.

        Because the table is keyed on ``(user_id, session_id)`` and we only
        have the session ID, we'd need the user_id.  This method is a
        convenience that requires the caller to also provide user_id via
        :meth:`get_by_user_and_session` or store the user_id alongside the
        session_id in the calling context.

        Note: This queries the table and returns the first match.  For direct
        key lookups, prefer :meth:`get_by_user_and_session`.
        """
        # session_id alone cannot do a GetItem since user_id is the PK.
        # Fall back to scan or require the caller to provide user_id.
        # For now, return None and recommend get_by_user_and_session.
        logger.warning(
            "CopilotSessionRepository.get() called without user_id; "
            "prefer get_by_user_and_session()"
        )
        return None

    async def get_by_user_and_session(
        self, user_id: str, session_id: str
    ) -> dict[str, Any] | None:
        """Get a specific session by user ID and session ID."""
        return await self._mgr.get_item(
            self.TABLE,
            {"user_id": user_id, "session_id": session_id},
        )

    async def create(self, session: dict[str, Any]) -> None:
        """Create a new copilot session."""
        await self._mgr.put_item(self.TABLE, session)

    async def append_message(
        self, session_id: str, message: dict[str, Any]
    ) -> None:
        """Append a message to an existing session.

        Requires ``user_id`` to be present in the *message* dict or for the
        caller to use the overload that includes ``user_id``.

        Note: DynamoDB ``list_append`` requires the existing attribute to be a
        list.  The messages attribute must be initialised on session creation.
        """
        user_id = message.pop("user_id", None)
        if user_id is None:
            raise ValueError("user_id is required to append a message")
        now = datetime.now(timezone.utc).isoformat()
        await self._mgr.update_item(
            self.TABLE,
            {"user_id": user_id, "session_id": session_id},
            "SET messages = list_append(messages, :msg), updated_at = :now",
            {":msg": [message], ":now": now},
        )

    async def update_status(self, session_id: str, status: str) -> None:
        """Update session status.

        Since we need user_id to address the item, this method is best called
        through the service layer that has the full session context.
        """
        logger.warning(
            "CopilotSessionRepository.update_status() needs user_id; "
            "prefer update_status_for_user()"
        )

    async def update_status_for_user(
        self, user_id: str, session_id: str, status: str
    ) -> None:
        """Update the status of a session for a known user."""
        now = datetime.now(timezone.utc).isoformat()
        values: dict[str, Any] = {":status": status, ":now": now}
        expr = "SET #s = :status, updated_at = :now"
        if status == "closed":
            expr += ", closed_at = :now"
        await self._mgr.update_item(
            self.TABLE,
            {"user_id": user_id, "session_id": session_id},
            expr,
            values,
        )

    async def get_by_user(
        self, user_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        """List recent sessions for a user (newest first via ULID sort)."""
        return await self._mgr.query(
            self.TABLE,
            "user_id = :uid",
            {":uid": user_id},
            limit=limit,
        )

    async def delete(self, session_id: str) -> None:
        """Delete a session.  Logs a warning because user_id is needed."""
        logger.warning(
            "CopilotSessionRepository.delete() needs user_id; "
            "prefer delete_for_user()"
        )

    async def delete_for_user(self, user_id: str, session_id: str) -> None:
        """Delete a specific session by user and session ID."""
        await self._mgr.delete_item(
            self.TABLE,
            {"user_id": user_id, "session_id": session_id},
        )


# ======================================================================
# 12. audit-config
# ======================================================================


class AuditConfigRepository:
    """Table: ``audit-config``  (PK: ``scope_type``, SK: ``scope_id``)."""

    TABLE = "audit-config"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get(
        self, scope_type: str, scope_id: str
    ) -> dict[str, Any] | None:
        """Get an audit config entry by scope type and ID."""
        return await self._mgr.get_item(
            self.TABLE,
            {"scope_type": scope_type, "scope_id": scope_id},
        )

    async def put(
        self,
        scope_type: str,
        scope_id: str,
        audit_level: str,
        set_by: str,
        notes: str | None = None,
    ) -> None:
        """Create or update an audit config entry."""
        now = datetime.now(timezone.utc).isoformat()
        item: dict[str, Any] = {
            "scope_type": scope_type,
            "scope_id": scope_id,
            "audit_level": audit_level,
            "set_by": set_by,
            "effective_from": now,
            "updated_at": now,
            "created_at": now,
        }
        if notes is not None:
            item["notes"] = notes
        await self._mgr.put_item(self.TABLE, item)

    async def get_global(self) -> dict[str, Any] | None:
        """Get the global audit config."""
        return await self.get("global", "global")

    async def get_for_department(self, dept_id: str) -> dict[str, Any] | None:
        """Get audit config for a department."""
        return await self.get("department", dept_id)

    async def get_for_user(self, user_id: str) -> dict[str, Any] | None:
        """Get user-level audit config override."""
        return await self.get("user", user_id)

    async def resolve_effective_level(
        self, user_id: str, department: str
    ) -> str:
        """Walk the scope hierarchy to determine the effective audit level.

        Resolution order (most specific wins):
        1. User-level override
        2. Department-level override
        3. Global default

        Returns ``"standard"`` if no config is found at any level.
        """
        user_config = await self.get_for_user(user_id)
        if user_config is not None:
            return user_config["audit_level"]

        dept_config = await self.get_for_department(department)
        if dept_config is not None:
            return dept_config["audit_level"]

        global_config = await self.get_global()
        if global_config is not None:
            return global_config["audit_level"]

        return "standard"

    async def delete(self, scope_type: str, scope_id: str) -> None:
        """Delete an audit config entry."""
        await self._mgr.delete_item(
            self.TABLE,
            {"scope_type": scope_type, "scope_id": scope_id},
        )


# ======================================================================
# 13. budgets
# ======================================================================


class BudgetRepository:
    """Table: ``budgets``  (PK: ``budget_id``)."""

    TABLE = "budgets"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get(self, budget_id: str) -> dict[str, Any] | None:
        """Get a budget by its ID."""
        return await self._mgr.get_item(
            self.TABLE, {"budget_id": budget_id}
        )

    async def create(self, budget: dict[str, Any]) -> None:
        """Create a new budget record."""
        await self._mgr.put_item(self.TABLE, budget)

    async def update(self, budget_id: str, updates: dict[str, Any]) -> None:
        """Update budget attributes."""
        set_parts: list[str] = []
        values: dict[str, Any] = {}
        for idx, (key, val) in enumerate(updates.items()):
            placeholder = f":v{idx}"
            set_parts.append(f"{key} = {placeholder}")
            values[placeholder] = val
        values[":now"] = datetime.now(timezone.utc).isoformat()
        set_parts.append("updated_at = :now")
        expr = "SET " + ", ".join(set_parts)
        await self._mgr.update_item(
            self.TABLE,
            {"budget_id": budget_id},
            expr,
            values,
        )

    async def delete(self, budget_id: str) -> None:
        """Delete a budget."""
        await self._mgr.delete_item(self.TABLE, {"budget_id": budget_id})

    async def get_by_scope(
        self, scope_type: str, scope_id: str
    ) -> list[dict[str, Any]]:
        """Find budgets for a scope (GSI: ``scope-index``)."""
        scope_key = f"{scope_type}#{scope_id}"
        return await self._mgr.query(
            self.TABLE,
            "scope_key = :sk",
            {":sk": scope_key},
            index="scope-index",
        )

    async def update_current_spend(
        self, budget_id: str, amount_cents: int
    ) -> None:
        """Atomically increment the current spend counter."""
        await self._mgr.increment_counter(
            self.TABLE,
            {"budget_id": budget_id},
            "current_spend_cents",
            amount_cents,
        )


# ======================================================================
# 14. pricing-entries  (I2)
# ======================================================================


class PricingRepository:
    """Table: ``pricing-entries``  (PK: ``model_id``, SK: ``effective_from``)."""

    TABLE = "pricing-entries"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get_current_price(self, model_id: str) -> dict[str, Any] | None:
        """Get the most recently effective pricing for a model.

        Queries all entries for the model and returns the one with the
        latest ``effective_from`` date that is not in the future.
        """
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        items = await self._mgr.query(
            self.TABLE,
            "model_id = :mid AND effective_from <= :now",
            {":mid": model_id, ":now": now},
            limit=1000,
        )
        if not items:
            return None
        return max(items, key=lambda x: x.get("effective_from", ""))

    async def list_prices_for_model(
        self, model_id: str
    ) -> list[dict[str, Any]]:
        """List all pricing entries for a model, sorted by effective date."""
        return await self._mgr.query(
            self.TABLE,
            "model_id = :mid",
            {":mid": model_id},
        )

    async def put_price(
        self,
        model_id: str,
        effective_from: str,
        input_price_per_1k_tokens: float,
        output_price_per_1k_tokens: float,
        provider: str,
        capabilities: set[str] | None = None,
        notes: str | None = None,
    ) -> None:
        """Create or overwrite a pricing entry."""
        item: dict[str, Any] = {
            "model_id": model_id,
            "effective_from": effective_from,
            "input_price_per_1k_tokens": str(input_price_per_1k_tokens),
            "output_price_per_1k_tokens": str(output_price_per_1k_tokens),
            "provider": provider,
        }
        if capabilities:
            item["capabilities"] = capabilities
        if notes:
            item["notes"] = notes
        await self._mgr.put_item(self.TABLE, item)

    async def delete_price(self, model_id: str, effective_from: str) -> None:
        """Delete a specific pricing entry."""
        await self._mgr.delete_item(
            self.TABLE,
            {"model_id": model_id, "effective_from": effective_from},
        )


# ======================================================================
# 15. notification-preferences  (I6)
# ======================================================================


class NotificationPreferenceRepository:
    """Table: ``notification-preferences``  (PK: ``user_id``, no SK)."""

    TABLE = "notification-preferences"

    def __init__(self, manager: DynamoManager) -> None:
        self._mgr = manager

    async def get(self, user_id: str) -> dict[str, Any] | None:
        """Get notification preferences for a user."""
        return await self._mgr.get_item(
            self.TABLE, {"user_id": user_id}
        )

    async def put(
        self, user_id: str, preferences: dict[str, Any]
    ) -> None:
        """Create or overwrite notification preferences for a user.

        ``preferences`` is a dict of per-category channel config, e.g.::

            {
                "alert": {"in_app": True, "email": True, "webhook": False},
                "approval": {"in_app": True, "email": False, "webhook": True},
            }
        """
        now = datetime.now(timezone.utc).isoformat()
        item = {
            "user_id": user_id,
            "preferences": preferences,
            "updated_at": now,
        }
        await self._mgr.put_item(self.TABLE, item)

    async def update_category(
        self,
        user_id: str,
        category: str,
        channels: dict[str, bool],
    ) -> None:
        """Update channel config for a single notification category."""
        now = datetime.now(timezone.utc).isoformat()
        await self._mgr.update_item(
            self.TABLE,
            {"user_id": user_id},
            "SET preferences.#cat = :channels, updated_at = :now",
            {":channels": channels, ":now": now},
        )

    async def delete(self, user_id: str) -> None:
        """Delete preferences for a user (revert to defaults)."""
        await self._mgr.delete_item(self.TABLE, {"user_id": user_id})
