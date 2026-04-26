"""Redis Streams based inter-agent message bus.

Provides ``MessageBus`` -- the transport layer for :class:`AgentMessage`
objects flowing between agents during a MOB execution.  Each execution gets
its own Redis Stream keyed as ``mob:{mob_id}:exec:{execution_id}:messages``.

The bus uses ``redis.asyncio`` following the same connection pattern as
the rest of the platform (see ``a2tw_dal.cache.manager.CacheManager``).
"""

from __future__ import annotations

import json
import logging
from typing import Any

import redis.asyncio as aioredis

from a2tw_common.message_protocol import (
    AgentMessage,
    ValidationResult,
    validate_message_format,
)

logger = logging.getLogger(__name__)


class MessageBus:
    """Redis Streams transport for inter-agent messages.

    Args:
        redis_url: Redis connection URL.  Defaults to local dev instance.
    """

    def __init__(self, redis_url: str = "redis://localhost:6379") -> None:
        self._redis: aioredis.Redis = aioredis.from_url(
            redis_url, decode_responses=True
        )

    # -- helpers --------------------------------------------------------

    @staticmethod
    def _stream_key(mob_id: str, execution_id: str) -> str:
        return f"mob:{mob_id}:exec:{execution_id}:messages"

    @staticmethod
    def _serialize(message: AgentMessage) -> dict[str, str]:
        """Flatten an AgentMessage into a dict[str, str] for XADD."""
        d = message.to_dict()
        # Redis Stream fields must be strings.
        # Payload (a dict) is stored as a JSON string.
        d["payload"] = json.dumps(d["payload"], default=str)
        d["sequence_number"] = str(d["sequence_number"])
        # to_agent_id may be None (broadcast); store empty string.
        if d["to_agent_id"] is None:
            d["to_agent_id"] = ""
        return d

    @staticmethod
    def _deserialize(fields: dict[str, str]) -> AgentMessage:
        """Reconstruct an AgentMessage from Redis Stream entry fields."""
        data: dict[str, Any] = dict(fields)
        # Restore nested payload dict.
        data["payload"] = json.loads(data["payload"])
        data["sequence_number"] = int(data["sequence_number"])
        # Restore None for broadcast.
        if data.get("to_agent_id") == "":
            data["to_agent_id"] = None
        return AgentMessage.from_dict(data)

    # -- send / receive -------------------------------------------------

    async def send(self, message: AgentMessage, execution_id: str) -> str:
        """Send a message to the execution's Redis Stream.

        Returns the Redis-assigned stream entry ID.
        """
        key = self._stream_key(message.mob_id, execution_id)
        entry_id: str = await self._redis.xadd(key, self._serialize(message))
        logger.debug(
            "Sent message %s -> stream %s (entry %s)",
            message.id,
            key,
            entry_id,
        )
        return entry_id

    async def receive(
        self,
        mob_id: str,
        execution_id: str,
        agent_id: str,
        timeout_ms: int = 5000,
        last_id: str = "0",
    ) -> AgentMessage | None:
        """Receive the next message addressed to *agent_id* (or broadcast).

        Uses ``XREAD`` with a blocking timeout so the caller can poll
        efficiently.  Returns ``None`` if no matching message arrives
        within *timeout_ms*.
        """
        key = self._stream_key(mob_id, execution_id)
        results = await self._redis.xread(
            {key: last_id}, count=100, block=timeout_ms
        )
        if not results:
            return None

        # results is a list of [stream_name, [(entry_id, fields), ...]]
        for _stream_name, entries in results:
            for _entry_id, fields in entries:
                msg = self._deserialize(fields)
                # Match: addressed to this agent OR broadcast (to_agent_id is None)
                if msg.to_agent_id is None or msg.to_agent_id == agent_id:
                    return msg

        return None

    async def receive_all(
        self,
        mob_id: str,
        execution_id: str,
        since_id: str = "0",
    ) -> list[AgentMessage]:
        """Return all messages in the stream since *since_id*.

        Non-blocking; returns an empty list if the stream does not exist
        or has no entries after *since_id*.
        """
        key = self._stream_key(mob_id, execution_id)
        # XRANGE is inclusive on start; use "(" prefix to exclude since_id
        # when it isn't "0" (the sentinel for "from the beginning").
        start = since_id if since_id == "0" else f"({since_id}"
        entries = await self._redis.xrange(key, min=start, max="+")
        return [self._deserialize(fields) for _entry_id, fields in entries]

    async def broadcast(self, message: AgentMessage, execution_id: str) -> str:
        """Send a broadcast message (``to_agent_id = None``).

        Convenience wrapper that ensures ``to_agent_id`` is cleared before
        sending.
        """
        message.to_agent_id = None
        return await self.send(message, execution_id)

    async def get_conversation(
        self,
        mob_id: str,
        execution_id: str,
        correlation_id: str,
    ) -> list[AgentMessage]:
        """Return all messages sharing the given *correlation_id*."""
        all_msgs = await self.receive_all(mob_id, execution_id, since_id="0")
        return [m for m in all_msgs if m.correlation_id == correlation_id]

    async def cleanup(self, mob_id: str, execution_id: str) -> None:
        """Delete the stream after the execution completes."""
        key = self._stream_key(mob_id, execution_id)
        deleted = await self._redis.delete(key)
        if deleted:
            logger.info("Cleaned up stream %s", key)

    async def validate_and_send(
        self,
        message: AgentMessage,
        execution_id: str,
        sender_output_spec: dict[str, Any] | None,
        receiver_input_spec: dict[str, Any] | None,
    ) -> tuple[str, ValidationResult]:
        """Validate format then send.  Returns ``(entry_id, validation_result)``.

        The message is sent regardless of validation warnings, but is
        **not** sent if validation produces errors.
        """
        result = validate_message_format(
            message, input_spec=receiver_input_spec, output_spec=sender_output_spec
        )

        if not result.valid:
            logger.warning(
                "Message %s failed validation: %s", message.id, result.errors
            )
            return "", result

        entry_id = await self.send(message, execution_id)
        return entry_id, result

    def close(self) -> None:
        """Schedule closure of the underlying Redis connection.

        For use in synchronous shutdown hooks.  Callers in async context
        should ``await bus._redis.aclose()`` directly if needed.
        """
        # redis.asyncio.Redis.close() is a synchronous method that
        # marks the connection pool for closure.
        self._redis.close()
