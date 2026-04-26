"""DynamoDB access layer.

Provides ``DynamoManager`` -- a thin wrapper around aioboto3 that handles
table-name prefixing, serialization helpers, batch writes with retry, and
atomic counter increments.
"""

from __future__ import annotations

import logging
from typing import Any

import aioboto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# Maximum items per BatchWriteItem request (DynamoDB hard limit).
_BATCH_WRITE_MAX = 25


class DynamoManager:
    """High-level DynamoDB operations.

    All table names are automatically resolved to
    ``{table_prefix}-{table_name}`` to match the naming convention from
    ``18-data-model.md`` (e.g. ``a2tw-local-credential-metadata``).

    Args:
        session: An ``aioboto3.Session`` instance.
        table_prefix: Prefix prepended to every table name.
        region: AWS region for the DynamoDB resource.
        endpoint_url: Optional endpoint URL for local development (e.g.
            ``http://localhost:8000``).
    """

    def __init__(
        self,
        session: aioboto3.Session,
        table_prefix: str,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
    ) -> None:
        self._session = session
        self._table_prefix = table_prefix
        self._region = region
        self._endpoint_url = endpoint_url

    # ------------------------------------------------------------------
    # Table name resolution
    # ------------------------------------------------------------------

    def _full_table_name(self, table: str) -> str:
        """Return the prefixed table name."""
        return f"{self._table_prefix}-{table}"

    def _resource_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"region_name": self._region}
        if self._endpoint_url:
            kwargs["endpoint_url"] = self._endpoint_url
        return kwargs

    # ------------------------------------------------------------------
    # Single-item operations
    # ------------------------------------------------------------------

    async def put_item(self, table: str, item: dict[str, Any]) -> None:
        """Write a single item to *table*.

        Overwrites an existing item with the same key.
        """
        full_name = self._full_table_name(table)
        async with self._session.resource("dynamodb", **self._resource_kwargs()) as dynamo:
            tbl = await dynamo.Table(full_name)
            await tbl.put_item(Item=item)
            logger.debug("put_item to %s", full_name)

    async def get_item(self, table: str, key: dict[str, Any]) -> dict[str, Any] | None:
        """Retrieve a single item from *table* by its primary key.

        Returns ``None`` if the item does not exist.
        """
        full_name = self._full_table_name(table)
        async with self._session.resource("dynamodb", **self._resource_kwargs()) as dynamo:
            tbl = await dynamo.Table(full_name)
            response = await tbl.get_item(Key=key)
            item = response.get("Item")
            if item is None:
                logger.debug("get_item miss on %s key=%s", full_name, key)
            return item

    async def delete_item(self, table: str, key: dict[str, Any]) -> None:
        """Delete a single item from *table* by its primary key."""
        full_name = self._full_table_name(table)
        async with self._session.resource("dynamodb", **self._resource_kwargs()) as dynamo:
            tbl = await dynamo.Table(full_name)
            await tbl.delete_item(Key=key)
            logger.debug("delete_item from %s key=%s", full_name, key)

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    async def query(
        self,
        table: str,
        key_condition: str,
        values: dict[str, Any],
        *,
        index: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Query *table* using a key-condition expression.

        Args:
            table: Logical table name (prefix applied automatically).
            key_condition: A DynamoDB KeyConditionExpression string, e.g.
                ``"user_id = :uid AND begins_with(sort_key, :prefix)"``.
            values: ExpressionAttributeValues mapping.
            index: Optional Global Secondary Index name.
            limit: Maximum number of items to return.

        Returns:
            A list of item dicts.
        """
        full_name = self._full_table_name(table)
        async with self._session.resource("dynamodb", **self._resource_kwargs()) as dynamo:
            tbl = await dynamo.Table(full_name)
            kwargs: dict[str, Any] = {
                "KeyConditionExpression": key_condition,
                "ExpressionAttributeValues": values,
                "Limit": limit,
            }
            if index:
                kwargs["IndexName"] = index

            response = await tbl.query(**kwargs)
            items: list[dict[str, Any]] = response.get("Items", [])
            logger.debug(
                "query on %s returned %d items (limit=%d)",
                full_name,
                len(items),
                limit,
            )
            return items

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def update_item(
        self,
        table: str,
        key: dict[str, Any],
        update_expr: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        """Update an item with an UpdateExpression and return the new values.

        Args:
            table: Logical table name.
            key: Primary key of the item.
            update_expr: DynamoDB UpdateExpression string, e.g.
                ``"SET #s = :val"``.
            values: ExpressionAttributeValues mapping.

        Returns:
            The full updated item (``ALL_NEW``).
        """
        full_name = self._full_table_name(table)
        async with self._session.resource("dynamodb", **self._resource_kwargs()) as dynamo:
            tbl = await dynamo.Table(full_name)
            response = await tbl.update_item(
                Key=key,
                UpdateExpression=update_expr,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
            return response.get("Attributes", {})

    # ------------------------------------------------------------------
    # Atomic counter
    # ------------------------------------------------------------------

    async def increment_counter(
        self,
        table: str,
        key: dict[str, Any],
        field: str,
        amount: int = 1,
    ) -> int:
        """Atomically increment a numeric *field* by *amount* using ADD.

        Creates the field with value *amount* if it does not exist.

        Returns:
            The new value of the counter.
        """
        result = await self.update_item(
            table=table,
            key=key,
            update_expr=f"ADD {field} :inc",
            values={":inc": amount},
        )
        return int(result.get(field, amount))

    # ------------------------------------------------------------------
    # Batch write
    # ------------------------------------------------------------------

    async def batch_write(self, table: str, items: list[dict[str, Any]]) -> None:
        """Batch-put a list of items to *table* with automatic chunking.

        DynamoDB limits ``BatchWriteItem`` to 25 items per request.  This
        method splits larger payloads into chunks and retries any unprocessed
        items (exponential back-off is handled by botocore's built-in retry
        config).
        """
        full_name = self._full_table_name(table)
        total = len(items)
        logger.info("batch_write %d items to %s", total, full_name)

        async with self._session.resource("dynamodb", **self._resource_kwargs()) as dynamo:
            for start in range(0, total, _BATCH_WRITE_MAX):
                chunk = items[start : start + _BATCH_WRITE_MAX]
                request_items = {
                    full_name: [{"PutRequest": {"Item": item}} for item in chunk]
                }
                try:
                    response = await dynamo.batch_write_item(
                        RequestItems=request_items,
                    )
                    # Handle unprocessed items
                    unprocessed = response.get("UnprocessedItems", {})
                    retry_count = 0
                    while unprocessed and retry_count < 5:
                        retry_count += 1
                        logger.warning(
                            "Retrying %d unprocessed items for %s (attempt %d)",
                            sum(len(v) for v in unprocessed.values()),
                            full_name,
                            retry_count,
                        )
                        response = await dynamo.batch_write_item(
                            RequestItems=unprocessed,
                        )
                        unprocessed = response.get("UnprocessedItems", {})

                    if unprocessed:
                        remaining = sum(len(v) for v in unprocessed.values())
                        logger.error(
                            "Failed to write %d items to %s after retries",
                            remaining,
                            full_name,
                        )
                        raise RuntimeError(
                            f"batch_write: {remaining} items remain unprocessed "
                            f"for table {full_name} after 5 retries"
                        )
                except ClientError:
                    logger.exception("batch_write failed for table %s", full_name)
                    raise

        logger.info("batch_write completed for %s (%d items)", full_name, total)
