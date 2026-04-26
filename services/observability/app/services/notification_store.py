"""Notification store using in-memory list."""
import uuid
from datetime import datetime, timezone


def create(notifications_list: list, user_id: str, notification_type: str, title: str, message: str) -> dict:
    """Create a new notification."""
    notification = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "type": notification_type,
        "title": title,
        "message": message,
        "read": False,
        "created_at": datetime.now(timezone.utc),
    }
    notifications_list.append(notification)
    return notification


def list_for_user(notifications_list: list, user_id: str) -> list[dict]:
    """List all notifications for a user, newest first."""
    return sorted(
        [n for n in notifications_list if n["user_id"] == user_id],
        key=lambda n: n["created_at"],
        reverse=True,
    )


def mark_read(notifications_list: list, notification_id: str) -> dict | None:
    """Mark a notification as read."""
    for n in notifications_list:
        if n["id"] == notification_id:
            n["read"] = True
            return n
    return None


def unread_count(notifications_list: list, user_id: str) -> int:
    """Count unread notifications for a user."""
    return sum(1 for n in notifications_list if n["user_id"] == user_id and not n["read"])
