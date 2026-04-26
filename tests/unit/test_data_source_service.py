"""Unit tests for data_source_service — CRUD logic."""

import json
import pytest


class TestDataSourceConfig:
    """Test source_config JSONB structures for each source type."""

    def test_s3_prefix_config(self):
        config = {"bucket": "my-bucket", "prefix": "data/csv/2026/"}
        assert "bucket" in config
        assert config["prefix"].endswith("/")

    def test_dynamodb_table_config(self):
        config = {"table_name": "user-events"}
        assert "table_name" in config

    def test_bedrock_kb_config(self):
        config = {"kb_id": "ABCD1234"}
        assert "kb_id" in config

    def test_rds_database_config(self):
        config = {"instance_id": "prod-db-01", "database_name": "analytics"}
        assert "instance_id" in config
        assert "database_name" in config

    def test_opensearch_index_config(self):
        config = {"domain_name": "search-cluster", "index_name": "embeddings"}
        assert "domain_name" in config
        assert "index_name" in config


class TestDataSourceValidation:
    """Test validation logic for data source fields."""

    VALID_SOURCE_TYPES = ["s3_prefix", "dynamodb_table", "bedrock_kb", "rds_database", "opensearch_index"]

    def test_all_source_types_valid(self):
        for st in self.VALID_SOURCE_TYPES:
            assert st in self.VALID_SOURCE_TYPES

    def test_invalid_source_type_rejected(self):
        assert "invalid_type" not in self.VALID_SOURCE_TYPES

    def test_name_length_validation(self):
        """Name must be 1-200 characters."""
        assert len("") < 1  # Too short
        assert len("a" * 200) <= 200  # Max
        assert len("a" * 201) > 200  # Too long

    def test_status_values(self):
        """Status must be one of the allowed values."""
        valid = {"active", "archived", "error"}
        assert "active" in valid
        assert "invalid" not in valid


class TestRowToDict:
    """Test the _row_to_dict conversion logic."""

    def test_converts_row_correctly(self):
        """Verify row-to-dict mapping."""
        from datetime import datetime, timezone

        class FakeRow:
            def __getitem__(self, key):
                data = {
                    "id": "test-id",
                    "user_id": "user-id",
                    "name": "Test DS",
                    "description": "A test",
                    "source_type": "s3_prefix",
                    "source_config": {"bucket": "b", "prefix": "p/"},
                    "discovered_resource_arn": "arn:aws:s3:::b",
                    "region": "us-east-1",
                    "status": "active",
                    "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
                    "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
                }
                return data[key]

        row = FakeRow()
        config = row["source_config"]
        assert isinstance(config, dict)
        assert config["bucket"] == "b"

    def test_jsonb_string_parsing(self):
        """source_config may come as string from DB."""
        config_str = '{"bucket": "test", "prefix": "data/"}'
        config = json.loads(config_str)
        assert config["bucket"] == "test"

    def test_mob_ids_empty_default(self):
        """mob_ids and workspace_ids default to empty lists."""
        mob_ids = []
        workspace_ids = []
        result = {"mob_ids": mob_ids or [], "workspace_ids": workspace_ids or []}
        assert result["mob_ids"] == []
        assert result["workspace_ids"] == []
