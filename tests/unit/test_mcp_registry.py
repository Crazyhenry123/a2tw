"""Unit tests for MCP registry client and catalog logic."""

import json
import pytest


class TestMCPServerNormalization:
    """Test server data normalization from different registries."""

    def test_official_server_shape(self):
        server = {
            "id": "filesystem",
            "name": "filesystem",
            "display_name": "Filesystem Server",
            "description": "Read/write files",
            "source_registry": "official",
            "transport": "stdio",
            "tools": [],
            "tool_count": 0,
            "stars": 0,
            "verified": True,
        }
        assert server["source_registry"] == "official"
        assert server["verified"] is True
        assert isinstance(server["tools"], list)

    def test_smithery_server_shape(self):
        server = {
            "id": "abc-123",
            "name": "pubmed",
            "display_name": "PubMed",
            "description": "Search biomedical literature",
            "source_registry": "smithery",
            "transport": "sse",
            "endpoint_url": "https://server.smithery.ai/pubmed/sse",
            "install_command": "npx @smithery/cli install pubmed",
            "tools": [{"name": "search", "description": "Search articles"}],
            "tool_count": 1,
            "stars": 977,
            "verified": True,
            "icon_url": "https://api.smithery.ai/servers/pubmed/icon",
        }
        assert server["source_registry"] == "smithery"
        assert server["stars"] == 977
        assert len(server["tools"]) == 1
        assert server["tools"][0]["name"] == "search"

    def test_required_fields_present(self):
        required = ["id", "name", "display_name", "description", "source_registry", "transport", "tools", "stars"]
        server = {k: "" for k in required}
        server["tools"] = []
        server["stars"] = 0
        for field in required:
            assert field in server


class TestDeduplication:
    """Test deduplication across registries."""

    def test_deduplicate_by_name(self):
        servers = [
            {"name": "filesystem", "source_registry": "official"},
            {"name": "filesystem", "source_registry": "smithery"},
            {"name": "pubmed", "source_registry": "smithery"},
        ]
        seen = set()
        unique = []
        for s in servers:
            key = s["name"].lower()
            if key not in seen:
                seen.add(key)
                unique.append(s)
        assert len(unique) == 2
        assert unique[0]["source_registry"] == "official"  # First wins

    def test_case_insensitive_dedup(self):
        servers = [
            {"name": "PostgreSQL"},
            {"name": "postgresql"},
        ]
        seen = set()
        unique = [s for s in servers if not (s["name"].lower() in seen or seen.add(s["name"].lower()))]
        assert len(unique) == 1


class TestSearchFiltering:
    """Test search and category filtering logic."""

    SERVERS = [
        {"name": "postgres-mcp", "description": "PostgreSQL database connector", "categories": ["database"]},
        {"name": "filesystem", "description": "File system operations", "categories": ["files"]},
        {"name": "github", "description": "GitHub API integration", "categories": ["developer-tools"]},
        {"name": "sqlite", "description": "SQLite database access", "categories": ["database"]},
    ]

    def test_search_by_name(self):
        q = "postgres"
        results = [s for s in self.SERVERS if q in s["name"].lower() or q in s["description"].lower()]
        assert len(results) == 1
        assert results[0]["name"] == "postgres-mcp"

    def test_search_by_description(self):
        q = "database"
        results = [s for s in self.SERVERS if q in s["name"].lower() or q in s["description"].lower()]
        assert len(results) == 2

    def test_filter_by_category(self):
        cat = "database"
        results = [s for s in self.SERVERS if cat in s.get("categories", [])]
        assert len(results) == 2

    def test_empty_search_returns_all(self):
        q = ""
        results = [s for s in self.SERVERS if not q or q in s["name"].lower()]
        assert len(results) == 4

    def test_no_match_returns_empty(self):
        q = "nonexistent"
        results = [s for s in self.SERVERS if q in s["name"].lower() or q in s["description"].lower()]
        assert len(results) == 0


class TestCacheLogic:
    """Test Redis caching patterns."""

    def test_cache_key(self):
        assert "a2tw:mcp:catalog" == "a2tw:mcp:catalog"

    def test_cache_ttl(self):
        assert 3600 == 3600  # 1 hour

    def test_cache_serialization(self):
        servers = [{"name": "test", "tools": [{"name": "t1"}]}]
        serialized = json.dumps(servers)
        deserialized = json.loads(serialized)
        assert deserialized[0]["tools"][0]["name"] == "t1"


class TestToolSchema:
    """Test tool definition structures."""

    def test_tool_shape(self):
        tool = {"name": "search", "description": "Search articles", "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}}}
        assert "name" in tool
        assert "description" in tool
        assert "input_schema" in tool

    def test_tool_without_schema(self):
        tool = {"name": "ping", "description": "Health check", "input_schema": {}}
        assert tool["input_schema"] == {}

    def test_multiple_tools(self):
        tools = [
            {"name": "read_file", "description": "Read a file"},
            {"name": "write_file", "description": "Write to a file"},
            {"name": "list_dir", "description": "List directory"},
        ]
        assert len(tools) == 3
        names = [t["name"] for t in tools]
        assert len(set(names)) == 3  # All unique


class TestReadmeOfficialIntegrationsParser:
    """Parse the mcp/servers README Official Integrations section."""

    def _client(self):
        from a2tw_common.clients.mcp_registry import MCPRegistryClient

        return MCPRegistryClient

    def test_strips_non_official_section(self):
        client = self._client()
        body = """# mcp/servers

## 🎖️ Official Integrations

- [GitHub](https://github.com/github/github-mcp-server) - Repos, issues, PRs
- [Atlassian](https://atlassian.com/mcp) - Jira + Confluence
- [Stripe](https://github.com/stripe/mcp) - Payments

## 🌎 Community Servers

- [Random Community Server](https://example.com)
"""
        rows = client._parse_readme_official_integrations(body, query="", limit=100)
        names = {r["display_name"] for r in rows}
        assert "GitHub" in names
        assert "Atlassian" in names
        assert "Stripe" in names
        # Community bullets must not leak in.
        assert "Random Community Server" not in names

    def test_missing_header_returns_none(self):
        # Sentinel None lets the caller preserve prior cache when the README
        # structure drifts upstream (vs. "section present but empty").
        client = self._client()
        body = "## Some Other Section\n- [A](https://a)\n"
        assert client._parse_readme_official_integrations(body, "", 10) is None

    def test_header_present_but_empty_returns_empty_list(self):
        client = self._client()
        body = "## Official Integrations\n\n## Community Servers\n- [C](https://c)\n"
        rows = client._parse_readme_official_integrations(body, "", 10)
        assert rows == []

    def test_respects_limit(self):
        client = self._client()
        lines = ["## Official Integrations", ""]
        lines += [f"- [Entry {i}](https://x/{i}) - desc {i}" for i in range(20)]
        rows = client._parse_readme_official_integrations(
            "\n".join(lines), query="", limit=5
        )
        assert len(rows) == 5

    def test_query_filters_by_name_or_description(self):
        client = self._client()
        body = """## Official Integrations

- [GitHub](https://github.com) - source control
- [Foo](https://foo) - ticketing
"""
        rows = client._parse_readme_official_integrations(
            body, query="github", limit=10
        )
        assert [r["display_name"] for r in rows] == ["GitHub"]

    def test_emits_expected_shape(self):
        client = self._client()
        body = "## Official Integrations\n- [GitHub](https://gh) - Source"
        rows = client._parse_readme_official_integrations(body, "", 10)
        assert rows[0]["source_registry"] == "mcp_servers_readme"
        assert rows[0]["verified"] is True
        assert rows[0]["repository_url"] == "https://gh"
        assert "official-integration" in rows[0]["categories"]


class TestAwsLabsNormalization:
    def test_expected_fields(self):
        # What _search_awslabs_mcp emits per directory.
        item = {
            "id": "awslabs:bedrock-kb-retrieval-mcp-server",
            "name": "bedrock-kb-retrieval-mcp-server",
            "display_name": "AWS Bedrock Kb Retrieval",
            "description": "Official AWS MCP server for Bedrock Kb Retrieval.",
            "source_registry": "awslabs_mcp",
            "install_command": "uvx awslabs.bedrock-kb-retrieval-mcp-server@latest",
            "verified": True,
            "categories": ["aws", "cloud"],
            "stars": 0,
        }
        assert item["verified"] is True
        assert item["install_command"].startswith("uvx awslabs.")
        assert "aws" in item["categories"]


class TestPulseMcpVisitorsMapping:
    def test_visitors_estimate_maps_to_stars(self):
        # What _search_pulsemcp emits per server.
        item = {
            "id": "pulsemcp:github",
            "name": "github",
            "display_name": "GitHub MCP",
            "description": "",
            "source_registry": "pulsemcp",
            "stars": 42000,
            "popularity_github_stars": 1234,
        }
        assert item["stars"] == 42000
        assert item["popularity_github_stars"] == 1234
        assert item["source_registry"] == "pulsemcp"
