"""Inter-agent Message Protocol types and validation.

Defines the typed message envelope used for communication between agents
within a MOB execution, plus format validation against agent I/O specs.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class MessageType(str, Enum):
    """Types of messages agents can exchange during MOB execution."""

    TASK = "task"          # Supervisor -> Executor: "do this"
    RESULT = "result"      # Executor -> Supervisor: "here's the output"
    ERROR = "error"        # Any agent: "I failed"
    FEEDBACK = "feedback"  # Reviewer -> Author: "fix this"
    HANDOFF = "handoff"    # Serial pipeline: "your turn, here's context"
    STATUS = "status"      # Any: progress update


@dataclass
class AgentMessage:
    """Typed envelope for inter-agent communication.

    Every message flows through a Redis Stream keyed by MOB + execution.
    ``to_agent_id`` of ``None`` means broadcast to all agents in the MOB.
    """

    mob_id: str
    from_agent_id: str
    to_agent_id: str | None       # None = broadcast
    message_type: MessageType
    payload: dict[str, Any]
    format: str = "json"          # from MOB communication_format
    correlation_id: str = ""      # Links related messages
    sequence_number: int = 0
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dict suitable for Redis / JSON transport."""
        return {
            "id": self.id,
            "mob_id": self.mob_id,
            "from_agent_id": self.from_agent_id,
            "to_agent_id": self.to_agent_id,
            "message_type": self.message_type.value,
            "payload": self.payload,
            "format": self.format,
            "correlation_id": self.correlation_id,
            "sequence_number": self.sequence_number,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentMessage:
        """Deserialize from a plain dict (e.g. read from Redis Stream)."""
        created_at_raw = data.get("created_at")
        if isinstance(created_at_raw, str):
            created_at = datetime.fromisoformat(created_at_raw)
        elif isinstance(created_at_raw, datetime):
            created_at = created_at_raw
        else:
            created_at = datetime.now(timezone.utc)

        return cls(
            id=data.get("id", str(uuid.uuid4())),
            mob_id=data["mob_id"],
            from_agent_id=data["from_agent_id"],
            to_agent_id=data.get("to_agent_id"),
            message_type=MessageType(data["message_type"]),
            payload=data.get("payload", {}),
            format=data.get("format", "json"),
            correlation_id=data.get("correlation_id", ""),
            sequence_number=int(data.get("sequence_number", 0)),
            created_at=created_at,
        )


@dataclass
class ValidationResult:
    """Outcome of validating a message against agent I/O specs."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_message_format(
    message: AgentMessage,
    input_spec: dict[str, Any] | None,
    output_spec: dict[str, Any] | None,
) -> ValidationResult:
    """Validate a message against the sender's output_spec and the receiver's input_spec.

    Checks performed:
    - ``format`` matches both the output_spec's expected format and the
      input_spec's expected format (json / markdown / text).
    - Payload size does not exceed ``max_length`` from either spec.
    - All ``required_fields`` declared in the input_spec are present in
      the message payload.

    Args:
        message: The agent message to validate.
        input_spec: The receiving agent's declared input specification
            (may be ``None`` for broadcasts or unknown receivers).
        output_spec: The sending agent's declared output specification
            (may be ``None`` if not declared).

    Returns:
        A ``ValidationResult`` with ``valid=True`` if all checks pass.
    """
    errors: list[str] = []
    warnings: list[str] = []

    # -- format compatibility -------------------------------------------
    if output_spec:
        expected_out_fmt = output_spec.get("format")
        if expected_out_fmt and message.format != expected_out_fmt:
            errors.append(
                f"Message format '{message.format}' does not match "
                f"sender output_spec format '{expected_out_fmt}'"
            )

    if input_spec:
        expected_in_fmt = input_spec.get("format")
        if expected_in_fmt and message.format != expected_in_fmt:
            errors.append(
                f"Message format '{message.format}' does not match "
                f"receiver input_spec format '{expected_in_fmt}'"
            )

    # -- payload size ---------------------------------------------------
    import json as _json

    payload_json = _json.dumps(message.payload, default=str)
    payload_len = len(payload_json)

    for label, spec in [("output_spec", output_spec), ("input_spec", input_spec)]:
        if spec:
            max_length = spec.get("max_length")
            if max_length is not None and payload_len > int(max_length):
                errors.append(
                    f"Payload size ({payload_len}) exceeds {label} "
                    f"max_length ({max_length})"
                )

    # -- required fields ------------------------------------------------
    if input_spec:
        required_fields = input_spec.get("required_fields", [])
        for field_name in required_fields:
            if field_name not in message.payload:
                errors.append(
                    f"Required field '{field_name}' missing from payload"
                )

    if output_spec:
        required_fields = output_spec.get("required_fields", [])
        for field_name in required_fields:
            if field_name not in message.payload:
                warnings.append(
                    f"Sender output_spec required field '{field_name}' "
                    f"missing from payload"
                )

    return ValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )
