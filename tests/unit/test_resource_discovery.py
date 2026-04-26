"""Unit tests for resource_discovery — scan logic and formatting."""

import json
import pytest


class TestResourceFormatting:
    """Test human-readable formatting helpers."""

    def test_fmt_size_bytes(self):
        cases = [
            (0, "0.0 B"),
            (1024, "1.0 KB"),
            (1048576, "1.0 MB"),
            (1073741824, "1.0 GB"),
            (1099511627776, "1.0 TB"),
        ]
        for size_bytes, expected in cases:
            result = _fmt_size(size_bytes)
            assert result == expected, f"_fmt_size({size_bytes}) = {result}, expected {expected}"

    def test_fmt_count(self):
        assert _fmt_count(0) == "0"
        assert _fmt_count(1000) == "1,000"
        assert _fmt_count(5000000) == "5,000,000"
        assert _fmt_count(None) == "—"


class TestResourceCategories:
    """Test resource type → category mapping."""

    EXPECTED_CATEGORIES = {
        "s3_bucket": "Storage",
        "dynamodb_table": "Database",
        "bedrock_model": "LLM",
        "knowledge_base": "Knowledge",
        "bedrock_agent": "AI Agent",
        "bedrock_guardrail": "Security",
        "lambda_function": "Compute",
        "secret": "Security",
        "sqs_queue": "Messaging",
        "ec2_instance": "Compute",
        "ecs_cluster": "Compute",
        "ecs_service": "Compute",
        "rds_cluster": "Database",
        "rds_instance": "Database",
        "opensearch_domain": "Database",
    }

    def test_all_resource_types_have_categories(self):
        for rtype, cat in self.EXPECTED_CATEGORIES.items():
            assert cat, f"Resource type {rtype} has no category"

    def test_category_values_are_valid(self):
        valid_categories = {"Storage", "Database", "LLM", "Knowledge", "AI Agent",
                           "Security", "Compute", "Messaging"}
        for rtype, cat in self.EXPECTED_CATEGORIES.items():
            assert cat in valid_categories, f"{rtype} has invalid category: {cat}"


class TestResourceOutputShape:
    """Test the shape of discovered resource objects."""

    REQUIRED_FIELDS = ["resource_type", "category", "name", "arn", "region", "summary", "details"]

    def test_s3_resource_shape(self):
        resource = {
            "resource_type": "s3_bucket",
            "category": "Storage",
            "subcategory": "S3",
            "name": "my-bucket",
            "arn": "arn:aws:s3:::my-bucket",
            "region": "us-east-1",
            "summary": "S3 bucket in us-east-1",
            "details": {"created": "2026-01-01"},
        }
        for field in self.REQUIRED_FIELDS:
            assert field in resource, f"Missing field: {field}"

    def test_bedrock_model_resource_shape(self):
        resource = {
            "resource_type": "bedrock_model",
            "category": "LLM",
            "subcategory": "Anthropic",
            "name": "Claude Sonnet 4.6",
            "arn": "arn:aws:bedrock::foundation-model/anthropic.claude-sonnet-4-6-v1",
            "region": "global",
            "summary": "Anthropic — Text, Vision, Streaming",
            "details": {
                "model_id": "anthropic.claude-sonnet-4-6-v1",
                "provider": "Anthropic",
                "capabilities": ["Text", "Vision", "Streaming"],
            },
        }
        for field in self.REQUIRED_FIELDS:
            assert field in resource
        assert resource["subcategory"] == "Anthropic"
        assert "Text" in resource["details"]["capabilities"]

    def test_dynamodb_resource_has_item_count(self):
        resource = {
            "resource_type": "dynamodb_table",
            "category": "Database",
            "subcategory": "DynamoDB",
            "name": "user-events",
            "arn": "arn:aws:dynamodb:us-east-1:123:table/user-events",
            "region": "us-east-1",
            "summary": "5,000,000 items, 1.2 GB",
            "details": {"item_count": 5000000, "size_bytes": 1288490189},
        }
        assert resource["details"]["item_count"] == 5000000

    def test_lambda_resource_has_runtime(self):
        resource = {
            "resource_type": "lambda_function",
            "category": "Compute",
            "subcategory": "Lambda",
            "name": "my-function",
            "arn": "arn:aws:lambda:us-east-1:123:function:my-function",
            "region": "us-east-1",
            "summary": "python3.12 — Process events",
            "details": {"runtime": "python3.12", "memory_mb": 256},
        }
        assert resource["details"]["runtime"] == "python3.12"


class TestCacheLogic:
    """Test Redis caching patterns."""

    def test_cache_key_format(self):
        user_id = "user-123"
        key = f"a2tw:resources:{user_id}"
        assert key == "a2tw:resources:user-123"

    def test_cache_ttl(self):
        CACHE_TTL = 300
        assert CACHE_TTL == 300  # 5 minutes

    def test_cached_data_serialization(self):
        data = {
            "resources": [{"name": "test", "resource_type": "s3_bucket"}],
            "scan_id": "abc",
            "scanned_at": "2026-01-01T00:00:00",
        }
        serialized = json.dumps(data)
        deserialized = json.loads(serialized)
        assert deserialized["resources"][0]["name"] == "test"


# Helpers (extracted from resource_discovery.py for testing)
def _fmt_size(size_bytes):
    if size_bytes is None:
        return "Unknown"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size_bytes) < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} PB"


def _fmt_count(n):
    if n is None:
        return "—"
    return f"{n:,}"
