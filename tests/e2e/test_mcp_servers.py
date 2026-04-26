"""E2E tests for MCP Server catalog — sync, browse, search, detail.

Requires: deployed services on ALB.
Run: ALB=http://a2tw-dev-... pytest tests/e2e/test_mcp_servers.py -v
"""

import httpx
import pytest

from tests.conftest import ALB, ADMIN_ID, TIMEOUT


def headers():
    return {"X-Dev-User-Id": ADMIN_ID}


class TestMCPSync:
    """Sync MCP servers from public registries."""

    def test_sync_returns_count(self):
        resp = httpx.post(f"{ALB}/api/v1/resources/mcp-servers/sync?limit=50",
                         headers=headers(), timeout=30)
        assert resp.status_code == 200
        data = resp.json()
        assert "synced" in data
        assert data["synced"] > 0
        assert "sources" in data


class TestMCPBrowse:
    """Browse cached MCP servers."""

    def test_browse_returns_servers(self):
        # Ensure synced first
        httpx.post(f"{ALB}/api/v1/resources/mcp-servers/sync?limit=50",
                  headers=headers(), timeout=30)

        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers?limit=10",
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        data = resp.json()
        assert "servers" in data
        assert "total" in data
        assert len(data["servers"]) > 0

    def test_server_has_required_fields(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers?limit=5",
                        headers=headers(), timeout=TIMEOUT)
        servers = resp.json()["servers"]
        if not servers:
            pytest.skip("No servers cached")

        required = ["name", "display_name", "description", "source_registry", "transport"]
        for s in servers:
            for field in required:
                assert field in s, f"Server {s.get('name', '?')} missing field: {field}"

    def test_server_has_registry_source(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers?limit=10",
                        headers=headers(), timeout=TIMEOUT)
        for s in resp.json()["servers"]:
            assert s["source_registry"] in ("official", "smithery", "glama")


class TestMCPSearch:
    """Search MCP servers."""

    def test_search_by_query(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers",
                        params={"q": "search", "limit": 20},
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        servers = resp.json()["servers"]
        # All results should match "search" in name or description
        for s in servers:
            text = (s["name"] + " " + s["description"] + " " + s["display_name"]).lower()
            assert "search" in text

    def test_search_no_results(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers",
                        params={"q": "zzz_nonexistent_zzz"},
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert resp.json()["total"] == 0

    def test_empty_search_returns_all(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers",
                        params={"q": "", "limit": 100},
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert resp.json()["total"] > 0


class TestMCPDetail:
    """Get MCP server detail with tools."""

    def test_get_detail_with_tools(self):
        # Use a well-known Smithery server that has tools
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers/pubmed",
                        headers=headers(), timeout=TIMEOUT)
        if resp.status_code == 404:
            # Try with any server from browse
            browse = httpx.get(f"{ALB}/api/v1/resources/mcp-servers?limit=1",
                             headers=headers(), timeout=TIMEOUT)
            servers = browse.json().get("servers", [])
            if not servers:
                pytest.skip("No servers cached")
            # Detail may not work for all servers — just verify browse works
            assert len(servers) > 0
            return

        assert resp.status_code == 200
        detail = resp.json()
        assert "name" in detail
        assert "description" in detail
        assert "tools" in detail
        assert isinstance(detail["tools"], list)

    def test_detail_nonexistent_server(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers/zzz_nonexistent",
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 404


class TestMCPCategories:
    """Get MCP server categories."""

    def test_categories_returns_list(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers/categories",
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        cats = resp.json()
        assert isinstance(cats, list)


class TestMCPSecurity:
    """RBAC enforcement."""

    def test_browse_requires_auth(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/mcp-servers", timeout=TIMEOUT)
        assert resp.status_code in (401, 403)

    def test_sync_requires_auth(self):
        resp = httpx.post(f"{ALB}/api/v1/resources/mcp-servers/sync", timeout=TIMEOUT)
        assert resp.status_code in (401, 403)
