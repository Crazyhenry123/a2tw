"""Unit tests for message_protocol — AgentMessage serialization and validation."""

import json
import uuid

import pytest
from datetime import datetime, timezone

from packages.a2tw_common.a2tw_common.message_protocol import (
    AgentMessage,
    MessageType,
    ValidationResult,
    validate_message_format,
)


class TestMessageTypeEnum:

    def test_enum_values(self):
        """MessageType enum has the expected string values."""
        assert MessageType.TASK.value == "task"
        assert MessageType.RESULT.value == "result"
        assert MessageType.ERROR.value == "error"
        assert MessageType.FEEDBACK.value == "feedback"
        assert MessageType.HANDOFF.value == "handoff"
        assert MessageType.STATUS.value == "status"

    def test_enum_from_string(self):
        """MessageType can be constructed from its string value."""
        assert MessageType("task") is MessageType.TASK
        assert MessageType("result") is MessageType.RESULT


class TestAgentMessageRoundTrip:

    def test_to_dict_from_dict_roundtrip(self):
        """AgentMessage survives to_dict -> from_dict without data loss."""
        original = AgentMessage(
            mob_id="mob-1",
            from_agent_id="agent-a",
            to_agent_id="agent-b",
            message_type=MessageType.TASK,
            payload={"query": "hello", "context": [1, 2, 3]},
            format="json",
            correlation_id="corr-123",
            sequence_number=7,
        )

        data = original.to_dict()
        restored = AgentMessage.from_dict(data)

        assert restored.mob_id == original.mob_id
        assert restored.from_agent_id == original.from_agent_id
        assert restored.to_agent_id == original.to_agent_id
        assert restored.message_type == original.message_type
        assert restored.payload == original.payload
        assert restored.format == original.format
        assert restored.correlation_id == original.correlation_id
        assert restored.sequence_number == original.sequence_number
        assert restored.id == original.id

    def test_to_dict_format(self):
        """to_dict produces expected key set and types."""
        msg = AgentMessage(
            mob_id="mob-1",
            from_agent_id="agent-a",
            to_agent_id=None,
            message_type=MessageType.STATUS,
            payload={"progress": 50},
        )
        d = msg.to_dict()

        expected_keys = {
            "id", "mob_id", "from_agent_id", "to_agent_id",
            "message_type", "payload", "format", "correlation_id",
            "sequence_number", "created_at",
        }
        assert set(d.keys()) == expected_keys
        assert d["message_type"] == "status"
        assert d["to_agent_id"] is None


class TestValidateMessageFormat:

    def test_valid_message(self):
        """A well-formed message matching both specs passes validation."""
        msg = AgentMessage(
            mob_id="mob-1",
            from_agent_id="agent-a",
            to_agent_id="agent-b",
            message_type=MessageType.RESULT,
            payload={"answer": "42"},
            format="json",
        )
        input_spec = {"format": "json", "max_length": 10000, "required_fields": ["answer"]}
        output_spec = {"format": "json", "max_length": 10000}

        result = validate_message_format(msg, input_spec, output_spec)

        assert result.valid is True
        assert result.errors == []

    def test_oversized_payload_produces_error(self):
        """Payload exceeding max_length in input_spec -> error."""
        msg = AgentMessage(
            mob_id="mob-1",
            from_agent_id="agent-a",
            to_agent_id="agent-b",
            message_type=MessageType.RESULT,
            payload={"data": "x" * 5000},
            format="json",
        )
        input_spec = {"format": "json", "max_length": 100}
        output_spec = None

        result = validate_message_format(msg, input_spec, output_spec)

        assert result.valid is False
        assert any("max_length" in e for e in result.errors)

    def test_missing_required_fields_produces_error(self):
        """Payload missing required_fields from input_spec -> error."""
        msg = AgentMessage(
            mob_id="mob-1",
            from_agent_id="agent-a",
            to_agent_id="agent-b",
            message_type=MessageType.TASK,
            payload={"other": "value"},
            format="json",
        )
        input_spec = {"format": "json", "required_fields": ["query", "context"]}

        result = validate_message_format(msg, input_spec, None)

        assert result.valid is False
        assert any("query" in e for e in result.errors)
        assert any("context" in e for e in result.errors)

    def test_format_mismatch_produces_error(self):
        """Message format not matching input_spec format -> error."""
        msg = AgentMessage(
            mob_id="mob-1",
            from_agent_id="agent-a",
            to_agent_id="agent-b",
            message_type=MessageType.HANDOFF,
            payload={"text": "hello"},
            format="markdown",
        )
        input_spec = {"format": "json"}

        result = validate_message_format(msg, input_spec, None)

        assert result.valid is False
        assert any("format" in e.lower() for e in result.errors)
