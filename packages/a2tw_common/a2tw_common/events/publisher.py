"""EventBridge publisher for inter-service events."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class EventPublisher:
    """Publishes events to EventBridge (LocalStack for dev)."""

    def __init__(
        self,
        boto_session,
        endpoint_url: str | None = "http://localhost:4566",
        region: str = "us-east-1",
        bus_name: str = "a2tw-events",
    ) -> None:
        self._boto_session = boto_session
        self._endpoint_url = endpoint_url
        self._region = region
        self._bus_name = bus_name

    async def publish(
        self,
        source: str,
        detail_type: str,
        detail: dict,
    ) -> None:
        """Publish an event. Fire-and-forget -- errors are logged but don't raise."""
        try:
            kwargs = {"region_name": self._region}
            if self._endpoint_url:
                kwargs["endpoint_url"] = self._endpoint_url

            async with self._boto_session.client("events", **kwargs) as client:
                await client.put_events(
                    Entries=[
                        {
                            "Source": source,
                            "DetailType": detail_type,
                            "Detail": json.dumps(detail, default=str),
                            "EventBusName": self._bus_name,
                            "Time": datetime.now(timezone.utc),
                        }
                    ]
                )
            logger.debug(
                "Published event %s/%s to %s", source, detail_type, self._bus_name
            )
        except Exception:
            logger.warning(
                "Failed to publish event %s/%s",
                source,
                detail_type,
                exc_info=True,
            )
