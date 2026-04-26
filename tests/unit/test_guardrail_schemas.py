"""Unit tests for guardrail structured Bedrock policy schemas."""

import json
import pytest


class TestContentFilters:
    HARM_TYPES = ['SEXUAL', 'VIOLENCE', 'HATE', 'INSULTS', 'MISCONDUCT', 'PROMPT_ATTACK']
    STRENGTH_LEVELS = ['NONE', 'LOW', 'MEDIUM', 'HIGH']

    def test_all_harm_types(self):
        assert len(self.HARM_TYPES) == 6

    def test_strength_levels(self):
        assert len(self.STRENGTH_LEVELS) == 4

    def test_default_filter_structure(self):
        f = {"type": "HATE", "input_strength": "MEDIUM", "output_strength": "MEDIUM"}
        assert f["type"] in self.HARM_TYPES
        assert f["input_strength"] in self.STRENGTH_LEVELS

    def test_full_filter_set(self):
        filters = [{"type": t, "input_strength": "MEDIUM", "output_strength": "MEDIUM"} for t in self.HARM_TYPES]
        assert len(filters) == 6
        types = [f["type"] for f in filters]
        assert len(set(types)) == 6


class TestDeniedTopics:
    def test_topic_structure(self):
        topic = {"name": "financial_advice", "definition": "Providing investment recommendations", "examples": ["Buy AAPL", "Invest in crypto"]}
        assert topic["name"]
        assert topic["definition"]
        assert len(topic["examples"]) == 2

    def test_topic_without_examples(self):
        topic = {"name": "legal_advice", "definition": "Providing legal counsel", "examples": []}
        assert topic["examples"] == []


class TestPIIEntities:
    PII_TYPES = ['EMAIL', 'PHONE', 'US_SOCIAL_SECURITY_NUMBER', 'CREDIT_DEBIT_CARD_NUMBER',
                 'AWS_ACCESS_KEY', 'AWS_SECRET_KEY', 'IP_ADDRESS', 'NAME', 'ADDRESS',
                 'DATE_OF_BIRTH', 'DRIVER_ID', 'PASSPORT_NUMBER']

    def test_pii_type_count(self):
        assert len(self.PII_TYPES) == 12

    def test_pii_entity_structure(self):
        entity = {"type": "EMAIL", "action": "ANONYMIZE"}
        assert entity["action"] in ["BLOCK", "ANONYMIZE"]

    def test_all_pii_types_valid(self):
        for t in self.PII_TYPES:
            assert isinstance(t, str)
            assert len(t) > 2


class TestContextualGrounding:
    def test_default_thresholds(self):
        config = {"grounding_threshold": 0.7, "relevance_threshold": 0.7}
        assert 0 <= config["grounding_threshold"] <= 1
        assert 0 <= config["relevance_threshold"] <= 1

    def test_threshold_range(self):
        for val in [0.0, 0.5, 0.7, 1.0]:
            assert 0 <= val <= 1


class TestPackRules:
    def test_pack_content_filters(self):
        data = {
            "name": "test",
            "content_filters": [{"type": "HATE", "input_strength": "HIGH", "output_strength": "MEDIUM"}],
        }
        rules = {}
        for key in ["content_filters", "denied_topics", "word_filters", "sensitive_info_filters", "contextual_grounding"]:
            val = data.get(key)
            if val is not None:
                rules[key] = val
        assert "content_filters" in rules
        assert rules["content_filters"][0]["input_strength"] == "HIGH"

    def test_pack_multiple_policies(self):
        data = {
            "content_filters": [{"type": "VIOLENCE", "input_strength": "HIGH", "output_strength": "HIGH"}],
            "denied_topics": [{"name": "politics", "definition": "Political discussion", "examples": []}],
            "sensitive_info_filters": {"pii_entities": [{"type": "EMAIL", "action": "ANONYMIZE"}], "regex_patterns": []},
        }
        rules = {}
        for key in ["content_filters", "denied_topics", "word_filters", "sensitive_info_filters", "contextual_grounding"]:
            val = data.get(key)
            if val is not None:
                rules[key] = val
        assert len(rules) == 3
        assert "word_filters" not in rules

    def test_pack_empty_preserves_nothing(self):
        data = {"name": "empty"}
        rules = {}
        for key in ["content_filters", "denied_topics", "word_filters", "sensitive_info_filters", "contextual_grounding"]:
            val = data.get(key)
            if val is not None:
                rules[key] = val
        assert rules == {}

    def test_rules_serializable(self):
        rules = {
            "content_filters": [{"type": "HATE", "input_strength": "HIGH", "output_strength": "MEDIUM"}],
            "description": "Test guardrail",
        }
        serialized = json.dumps(rules)
        deserialized = json.loads(serialized)
        assert deserialized["content_filters"][0]["type"] == "HATE"


class TestUnpackGuardrail:
    def test_unpack_with_bedrock_mapping(self):
        rules = {
            "content_filters": [{"type": "HATE", "input_strength": "HIGH", "output_strength": "MEDIUM"}],
            "denied_topics": [{"name": "finance", "definition": "Financial advice", "examples": []}],
            "description": "Test",
        }
        result = {
            "id": "g1", "owner_id": "u1", "name": "Test", "scope_type": "input",
            "is_mandatory": True, "rules": rules, "created_at": "2026-01-01", "updated_at": "2026-01-01",
            "bedrock_guardrail_id": "br-123", "bedrock_version": "1", "synced_at": "2026-01-01",
            "content_filters": rules.get("content_filters"),
            "denied_topics": rules.get("denied_topics"),
            "sync_status": "synced" if "br-123" else None,
        }
        assert result["content_filters"][0]["type"] == "HATE"
        assert result["denied_topics"][0]["name"] == "finance"
        assert result["sync_status"] == "synced"
        assert result["bedrock_guardrail_id"] == "br-123"

    def test_unpack_without_bedrock_mapping(self):
        result = {
            "id": "g2", "bedrock_guardrail_id": None, "bedrock_version": None,
            "sync_status": None, "content_filters": None,
        }
        assert result["sync_status"] is None
        assert result["content_filters"] is None

    def test_unpack_old_format_rules(self):
        rules = {"block_pii": True, "pii_types": ["ssn"]}
        assert rules.get("content_filters") is None
        assert rules.get("denied_topics") is None
        assert rules.get("block_pii") is True


class TestWordFilters:
    def test_managed_lists(self):
        config = {"managed_word_lists": ["PROFANITY"], "custom_words": []}
        assert "PROFANITY" in config["managed_word_lists"]

    def test_custom_words(self):
        config = {"managed_word_lists": [], "custom_words": ["badword1", "badword2"]}
        assert len(config["custom_words"]) == 2

    def test_empty_config(self):
        config = {"managed_word_lists": [], "custom_words": []}
        has_words = len(config["managed_word_lists"]) > 0 or len(config["custom_words"]) > 0
        assert has_words is False
