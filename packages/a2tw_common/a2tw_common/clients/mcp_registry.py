"""MCP Server Registry Client — pulls from Official MCP Registry, Smithery,
npm, PyPI, the mcp/servers Official Integrations README, awslabs/mcp, and
PulseMCP.

Normalizes servers from multiple registries into a common format for
the A2TW resource catalog.

Sources:
  1. Official MCP Registry (registry.modelcontextprotocol.io)
  2. Smithery (registry.smithery.ai)
  3. npm Registry (registry.npmjs.org) — keyword search for mcp-server packages
  4. PyPI (pypi.org) — mcp-server packages via JSON API
  5. mcp/servers README — Official Integrations section (vendor-verified)
  6. awslabs/mcp — official AWS MCP servers (vendor-verified)
  7. PulseMCP — sub-registry with visitorsEstimate popularity signal
"""

import asyncio
import logging
import re
from typing import Any

import httpx

from a2tw_common.clients.github import GITHUB_API, GITHUB_RAW, github_headers

logger = logging.getLogger(__name__)

OFFICIAL_REGISTRY = "https://registry.modelcontextprotocol.io/v0"
SMITHERY_REGISTRY = "https://registry.smithery.ai"
NPM_REGISTRY = "https://registry.npmjs.org"
PYPI_API = "https://pypi.org"
PULSEMCP_API = "https://api.pulsemcp.com/v0beta"
# Cap outbound concurrency so parallel sync + SSE streams can't exceed
# PulseMCP's good-neighbor rate (they publish no hard limit, but keeping
# concurrency modest avoids getting our IP blocked).
_PULSEMCP_SEM = asyncio.Semaphore(2)
MCP_SERVERS_README_URL = (
    f"{GITHUB_RAW}/modelcontextprotocol/servers/main/README.md"
)
AWSLABS_CONTENTS_URL = f"{GITHUB_API}/repos/awslabs/mcp/contents/src"
REQUEST_TIMEOUT = 15.0

ALL_SOURCES = (
    "official",
    "smithery",
    "npm",
    "pypi",
    "mcp_servers_readme",
    "awslabs_mcp",
    "pulsemcp",
)


class MCPRegistryClient:
    """Pull MCP servers from public registries."""

    async def search(
        self,
        query: str = "",
        category: str | None = None,
        limit: int = 50,
        source: str = "all",
    ) -> list[dict[str, Any]]:
        """Search MCP servers across registries."""
        results: list[dict] = []

        if source in ("all", "smithery"):
            results.extend(await self._search_smithery(query, limit))
        if source in ("all", "official"):
            results.extend(await self._search_official(query, limit))
        if source in ("all", "npm"):
            results.extend(await self._search_npm(query, limit))
        if source in ("all", "pypi"):
            results.extend(await self._search_pypi(query, limit))
        if source in ("all", "mcp_servers_readme"):
            results.extend(await self._search_mcp_servers_readme(query, limit))
        if source in ("all", "awslabs_mcp"):
            results.extend(await self._search_awslabs_mcp(query, limit))
        if source in ("all", "pulsemcp"):
            results.extend(await self._search_pulsemcp(query, limit))

        if category:
            results = [r for r in results if category.lower() in [c.lower() for c in r.get("categories", [])]]

        return self._deduplicate(results, limit)

    async def sync_catalog(self, limit: int = 200) -> list[dict[str, Any]]:
        """Pull a batch of MCP servers for catalog population."""
        per_source = max(limit // 4, 50)
        results: list[dict] = []
        results.extend(await self._search_smithery("", min(per_source, 100)))
        results.extend(await self._search_official("", min(per_source, 100)))
        results.extend(await self._search_npm("", min(per_source, 100)))
        results.extend(await self._search_pypi("", min(per_source, 50)))

        return self._deduplicate(results, limit)

    async def fetch_source(self, source: str, query: str = "", limit: int = 100) -> list[dict[str, Any]]:
        """Fetch a single source. Returns [] on failure or unknown source."""
        if source == "smithery":
            return await self._search_smithery(query, min(limit, 100))
        if source == "official":
            return await self._search_official(query, min(limit, 100))
        if source == "npm":
            return await self._search_npm(query, min(limit, 100))
        if source == "pypi":
            return await self._search_pypi(query, min(limit, 50))
        if source == "mcp_servers_readme":
            return await self._search_mcp_servers_readme(query, min(limit, 500))
        if source == "awslabs_mcp":
            return await self._search_awslabs_mcp(query, min(limit, 100))
        if source == "pulsemcp":
            return await self._search_pulsemcp(query, min(limit, 200))
        return []

    async def get_server_detail(self, server_id: str, source: str = "smithery") -> dict | None:
        """Get full detail for a single server."""
        if source == "smithery":
            return await self._get_smithery_detail(server_id)
        if source == "npm":
            return await self._get_npm_detail(server_id)
        if source == "pypi":
            return await self._get_pypi_detail(server_id)
        return None

    @staticmethod
    def _deduplicate(results: list[dict], limit: int) -> list[dict]:
        seen: set[str] = set()
        unique: list[dict] = []
        for r in results:
            key = f"{r.get('source_registry', '')}:{r['name'].lower()}"
            if key not in seen:
                seen.add(key)
                unique.append(r)
        return unique[:limit]

    # ── Official MCP Registry ──────────────────────────────────────

    async def _search_official(self, query: str, limit: int) -> list[dict]:
        try:
            params: dict[str, Any] = {"limit": min(limit, 100)}
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{OFFICIAL_REGISTRY}/servers", params=params)
                if resp.status_code != 200:
                    logger.warning("Official registry returned %d", resp.status_code)
                    return []
                data = resp.json()
                servers = data.get("servers", [])
                results = []
                for entry in servers:
                    s = entry.get("server", entry)
                    meta = entry.get("_meta", {})
                    name = s.get("name", "")
                    if query and query.lower() not in name.lower() and query.lower() not in (s.get("description", "") or "").lower():
                        continue

                    remotes = s.get("remotes", [])
                    transport = remotes[0].get("type", "stdio") if remotes else "stdio"
                    url = remotes[0].get("url", "") if remotes else ""

                    results.append({
                        "id": name,
                        "name": name,
                        "display_name": s.get("title", name),
                        "description": s.get("description", ""),
                        "source_registry": "official",
                        "repository_url": s.get("repository", {}).get("url", "") if isinstance(s.get("repository"), dict) else "",
                        "transport": transport,
                        "endpoint_url": url,
                        "install_command": "",
                        "categories": [],
                        "tools": [],
                        "tool_count": 0,
                        "stars": 0,
                        "verified": True,
                        "icon_url": "",
                    })
                return results
        except Exception:
            logger.warning("Official registry fetch failed", exc_info=True)
            return []

    # ── Smithery ───────────────────────────────────────────────────

    async def _search_smithery(self, query: str, limit: int) -> list[dict]:
        try:
            params: dict[str, Any] = {"limit": min(limit, 50)}
            if query:
                params["q"] = query
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{SMITHERY_REGISTRY}/servers", params=params)
                if resp.status_code != 200:
                    logger.warning("Smithery returned %d", resp.status_code)
                    return []
                data = resp.json()
                servers = data.get("servers", [])
                results = []
                for s in servers:
                    name = s.get("qualifiedName", s.get("displayName", ""))
                    results.append({
                        "id": s.get("id", name),
                        "name": name,
                        "display_name": s.get("displayName", name),
                        "description": s.get("description", ""),
                        "source_registry": "smithery",
                        "repository_url": s.get("homepage", ""),
                        "transport": "sse" if s.get("remote") else "stdio",
                        "endpoint_url": f"https://server.smithery.ai/{name}/sse" if s.get("isDeployed") else "",
                        "install_command": f"npx @smithery/cli install {name}" if not s.get("remote") else "",
                        "categories": [],
                        "tools": [],
                        "tool_count": 0,
                        "stars": s.get("useCount", 0),
                        "verified": s.get("verified", False),
                        "icon_url": s.get("iconUrl", ""),
                    })
                return results
        except Exception:
            logger.warning("Smithery fetch failed", exc_info=True)
            return []

    async def _get_smithery_detail(self, server_id: str) -> dict | None:
        """Get full detail including tools from Smithery."""
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{SMITHERY_REGISTRY}/servers/{server_id}")
                if resp.status_code != 200:
                    return None
                s = resp.json()
                tools = []
                for t in s.get("tools", []):
                    tools.append({
                        "name": t.get("name", ""),
                        "description": t.get("description", ""),
                        "input_schema": t.get("inputSchema", {}),
                    })
                name = s.get("qualifiedName", s.get("displayName", ""))
                return {
                    "id": s.get("id", name),
                    "name": name,
                    "display_name": s.get("displayName", name),
                    "description": s.get("description", ""),
                    "source_registry": "smithery",
                    "repository_url": s.get("homepage", ""),
                    "transport": "sse" if s.get("remote") else "stdio",
                    "endpoint_url": f"https://server.smithery.ai/{name}/sse" if s.get("isDeployed") else "",
                    "install_command": f"npx @smithery/cli install {name}" if not s.get("remote") else "",
                    "categories": [],
                    "tools": tools,
                    "tool_count": len(tools),
                    "stars": s.get("useCount", 0),
                    "verified": s.get("verified", False),
                    "icon_url": s.get("iconUrl", ""),
                    "readme": s.get("readme", ""),
                }
        except Exception:
            logger.warning("Smithery detail fetch failed for %s", server_id, exc_info=True)
            return None

    # ── npm Registry ──────────────────────────────────────────────

    async def _search_npm(self, query: str, limit: int) -> list[dict]:
        """Search npm for MCP server packages."""
        try:
            search_text = f"keywords:mcp mcp-server {query}".strip()
            params: dict[str, Any] = {"text": search_text, "size": min(limit, 100)}
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{NPM_REGISTRY}/-/v1/search", params=params)
                if resp.status_code != 200:
                    logger.warning("npm registry returned %d", resp.status_code)
                    return []
                data = resp.json()
                results = []
                for obj in data.get("objects", []):
                    pkg = obj.get("package", {})
                    name = pkg.get("name", "")
                    if not name:
                        continue
                    links = pkg.get("links", {})
                    repo_url = links.get("repository", "")
                    # Clean git+ssh:// and git+https:// prefixes
                    if repo_url:
                        repo_url = re.sub(r"^git\+(?:ssh://git@|https://)", "https://", repo_url)
                        repo_url = re.sub(r"\.git$", "", repo_url)
                    results.append({
                        "id": f"npm:{name}",
                        "name": name,
                        "display_name": name.split("/")[-1].replace("-", " ").title(),
                        "description": pkg.get("description", ""),
                        "source_registry": "npm",
                        "repository_url": repo_url,
                        "transport": "stdio",
                        "endpoint_url": "",
                        "install_command": f"npx -y {name}",
                        "categories": pkg.get("keywords", []),
                        "tools": [],
                        "tool_count": 0,
                        "stars": obj.get("downloads", {}).get("weekly", 0),
                        "verified": False,
                        "icon_url": "",
                    })
                return results
        except Exception:
            logger.warning("npm registry search failed", exc_info=True)
            return []

    async def _get_npm_detail(self, package_name: str) -> dict | None:
        """Get full detail for an npm MCP server package."""
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{NPM_REGISTRY}/{package_name}")
                if resp.status_code != 200:
                    return None
                data = resp.json()
                latest = data.get("dist-tags", {}).get("latest", "")
                version_data = data.get("versions", {}).get(latest, {})
                repo = data.get("repository", {})
                repo_url = repo.get("url", "") if isinstance(repo, dict) else ""
                if repo_url:
                    repo_url = re.sub(r"^git\+(?:ssh://git@|https://)", "https://", repo_url)
                    repo_url = re.sub(r"\.git$", "", repo_url)
                name = data.get("name", package_name)
                return {
                    "id": f"npm:{name}",
                    "name": name,
                    "display_name": name.split("/")[-1].replace("-", " ").title(),
                    "description": data.get("description", ""),
                    "source_registry": "npm",
                    "repository_url": repo_url,
                    "transport": "stdio",
                    "endpoint_url": "",
                    "install_command": f"npx -y {name}",
                    "categories": version_data.get("keywords", []),
                    "tools": [],
                    "tool_count": 0,
                    "stars": 0,
                    "verified": False,
                    "icon_url": "",
                    "readme": data.get("readme", ""),
                    "version": latest,
                    "homepage": data.get("homepage", ""),
                }
        except Exception:
            logger.warning("npm detail fetch failed for %s", package_name, exc_info=True)
            return None

    # ── PyPI ──────────────────────────────────────────────────────

    # Curated list of known, actively-maintained MCP server packages on PyPI.
    # PyPI has no search API, so we maintain a short list and fetch metadata.
    _KNOWN_PYPI_MCP_PACKAGES = [
        "mcp-server-sqlite",
        "mcp-server-filesystem",
        "mcp-server-git",
        "mcp-server-fetch",
        "mcp-server-time",
        "mcp-server-brave-search",
        "mcp-server-github",
        "mcp-server-postgres",
        "mcp-server-slack",
        "mcp-server-puppeteer",
        "mcp-server-memory",
        "mcp-server-sequential-thinking",
        "mcp-server-everything",
        "mcp-server-sentry",
        "mcp-server-google-maps",
        "mcp-server-aws-kb-retrieval",
        "mcp-server-raygun",
        "mcp-server-axiom",
        "mcp-server-tinybird",
        "mcp-server-blender",
        "mcp-server-youtube-transcript",
        "mcp-server-docker",
        "mcp-server-kubernetes",
        "mcp-server-playwright",
        "mcp-server-redis",
        "mcp-server-mongodb",
        "mcp-server-mysql",
        "mcp-server-neo4j",
        "mcp-server-elasticsearch",
        "mcp-server-openapi",
        "mcp-server-airtable",
        "mcp-server-notion",
        "mcp-server-linear",
        "mcp-server-pandoc",
        "mcp-server-shell",
    ]

    async def _search_pypi(self, query: str, limit: int) -> list[dict]:
        """Fetch metadata for known MCP server packages on PyPI."""
        try:
            q = query.lower()
            candidates = [
                p for p in self._KNOWN_PYPI_MCP_PACKAGES
                if not q or q in p.lower()
            ][:limit]

            results = []
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                for pkg_name in candidates:
                    detail = await self._get_pypi_brief(client, pkg_name)
                    if detail:
                        results.append(detail)
            return results
        except Exception:
            logger.warning("PyPI search failed", exc_info=True)
            return []

    async def _get_pypi_brief(self, client: httpx.AsyncClient, package_name: str) -> dict | None:
        """Fetch brief metadata for a PyPI package."""
        try:
            resp = await client.get(f"{PYPI_API}/pypi/{package_name}/json")
            if resp.status_code != 200:
                return None
            data = resp.json()
            info = data.get("info", {})
            name = info.get("name", package_name)
            project_urls = info.get("project_urls") or {}
            repo_url = (
                project_urls.get("Repository", "")
                or project_urls.get("Source", "")
                or project_urls.get("Homepage", "")
                or info.get("home_page", "")
            )
            return {
                "id": f"pypi:{name}",
                "name": name,
                "display_name": name.replace("-", " ").title(),
                "description": info.get("summary", ""),
                "source_registry": "pypi",
                "repository_url": repo_url,
                "transport": "stdio",
                "endpoint_url": "",
                "install_command": f"uvx {name}" if "mcp" in name.lower() else f"pip install {name}",
                "categories": [],
                "tools": [],
                "tool_count": 0,
                "stars": 0,
                "verified": False,
                "icon_url": "",
            }
        except Exception:
            return None

    async def _get_pypi_detail(self, package_name: str) -> dict | None:
        """Get full detail for a PyPI MCP server package."""
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{PYPI_API}/pypi/{package_name}/json")
                if resp.status_code != 200:
                    return None
                data = resp.json()
                info = data.get("info", {})
                name = info.get("name", package_name)
                project_urls = info.get("project_urls") or {}
                repo_url = (
                    project_urls.get("Repository", "")
                    or project_urls.get("Source", "")
                    or project_urls.get("Homepage", "")
                    or info.get("home_page", "")
                )
                return {
                    "id": f"pypi:{name}",
                    "name": name,
                    "display_name": name.replace("-", " ").title(),
                    "description": info.get("summary", ""),
                    "source_registry": "pypi",
                    "repository_url": repo_url,
                    "transport": "stdio",
                    "endpoint_url": "",
                    "install_command": f"uvx {name}" if "mcp" in name.lower() else f"pip install {name}",
                    "categories": list(info.get("keywords", "").split(",")) if info.get("keywords") else [],
                    "tools": [],
                    "tool_count": 0,
                    "stars": 0,
                    "verified": False,
                    "icon_url": "",
                    "readme": info.get("description", ""),
                    "version": info.get("version", ""),
                    "homepage": info.get("home_page", ""),
                    "license": info.get("license", ""),
                }
        except Exception:
            logger.warning("PyPI detail fetch failed for %s", package_name, exc_info=True)
            return None

    # ── mcp/servers README (Official Integrations) ────────────────
    #
    # Parses the "## 🎖️ Official Integrations" section of the
    # modelcontextprotocol/servers README. These are vendor-verified bullets
    # pointing at enterprise MCP servers (GitHub, Atlassian, Slack, Stripe, ...).
    # The README is fetched raw from the main branch and cached by the caller.

    # The mcp/servers README has restructured at least once since 2024.
    # Match either the old "Official Integrations" section or the current
    # "Reference Servers" section — both are vendor-verified bullet lists.
    _README_OFFICIAL_HEADER = re.compile(
        r"^##\s+.*(?:Official Integrations|Reference Servers|Third[- ]Party Servers)",
        re.IGNORECASE,
    )
    _README_NEXT_SECTION = re.compile(r"^##\s+[^\n]+")
    _README_LINK_LINE = re.compile(
        r"^\s*[-*]\s*"
        r"(?:<img[^>]*>\s*)?"          # optional icon image
        r"\*?\*?\[([^\]]+)\]\(([^)]+)\)\*?\*?"  # [name](url)
        r"\s*(?:[-–—:]\s*(.*))?$"       # optional trailing description
    )

    async def _search_mcp_servers_readme(
        self, query: str, limit: int
    ) -> list[dict]:
        """Parse mcp/servers README Official Integrations section.

        Returns ``[]`` on any upstream failure OR when the section header
        has drifted.  The catalog service treats "[] with prior items in
        cache" as a transient failure and preserves Tier 1 entries — so
        upstream README restructuring never silently nukes the hot set.
        """
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(MCP_SERVERS_README_URL)
                if resp.status_code != 200:
                    logger.warning(
                        "mcp/servers README fetch returned %d", resp.status_code
                    )
                    return []
                parsed = self._parse_readme_official_integrations(
                    resp.text, query, limit
                )
                if parsed is None:
                    logger.warning(
                        "mcp/servers README: Official Integrations header "
                        "not found — preserving prior cache via failure path"
                    )
                    return []
                return parsed
        except Exception:
            logger.warning("mcp/servers README fetch failed", exc_info=True)
            return []

    @classmethod
    def _parse_readme_official_integrations(
        cls, body: str, query: str, limit: int
    ) -> list[dict] | None:
        """Extract link bullets from the Official Integrations section.

        Returns ``None`` if the section header is absent — lets the caller
        distinguish structural drift from "section present but empty".
        """
        lines = body.splitlines()
        in_section = False
        saw_header = False
        q = query.lower()
        results: list[dict] = []
        for line in lines:
            if not in_section:
                if cls._README_OFFICIAL_HEADER.match(line):
                    in_section = True
                    saw_header = True
                continue
            # Section ends at the next H2.
            if cls._README_NEXT_SECTION.match(line):
                break
            m = cls._README_LINK_LINE.match(line)
            if not m:
                continue
            raw_name, url, description = m.group(1), m.group(2), m.group(3) or ""
            name = raw_name.strip()
            # Many READMEs wrap logos in anchor bullets with empty alt text.
            if not name:
                continue
            if q and q not in name.lower() and q not in description.lower():
                continue
            results.append(
                {
                    "id": f"readme:{name.lower()}",
                    "name": name.lower(),
                    "display_name": name,
                    "description": description.strip(),
                    "source_registry": "mcp_servers_readme",
                    "repository_url": url,
                    "transport": "stdio",
                    "endpoint_url": "",
                    "install_command": "",
                    "categories": ["official-integration"],
                    "tools": [],
                    "tool_count": 0,
                    "stars": 0,
                    "verified": True,
                    "icon_url": "",
                }
            )
            if len(results) >= limit:
                break
        if not saw_header:
            return None
        return results

    # ── awslabs/mcp ──────────────────────────────────────────────
    #
    # Lists the subdirectories of github.com/awslabs/mcp/tree/main/src —
    # each directory is one official AWS MCP server (Bedrock, DynamoDB, S3,
    # Lambda, Kendra, Athena, …).  Vendor-verified.

    async def _search_awslabs_mcp(self, query: str, limit: int) -> list[dict]:
        try:
            async with httpx.AsyncClient(
                timeout=REQUEST_TIMEOUT, headers=github_headers()
            ) as client:
                resp = await client.get(AWSLABS_CONTENTS_URL)
                if resp.status_code != 200:
                    logger.warning(
                        "awslabs/mcp contents returned %d", resp.status_code
                    )
                    return []
                entries = resp.json()
                q = query.lower()
                results: list[dict] = []
                for e in entries:
                    if e.get("type") != "dir":
                        continue
                    name = e.get("name", "")
                    if not name or not name.endswith("-mcp-server"):
                        continue
                    if q and q not in name.lower():
                        continue
                    display = name.replace("-mcp-server", "").replace("-", " ").title()
                    results.append(
                        {
                            "id": f"awslabs:{name}",
                            "name": name,
                            "display_name": f"AWS {display}",
                            "description": (
                                f"Official AWS MCP server for "
                                f"{display}."
                            ),
                            "source_registry": "awslabs_mcp",
                            "repository_url": e.get("html_url", ""),
                            "transport": "stdio",
                            "endpoint_url": "",
                            "install_command": f"uvx awslabs.{name}@latest",
                            "categories": ["aws", "cloud"],
                            "tools": [],
                            "tool_count": 0,
                            "stars": 0,
                            "verified": True,
                            "icon_url": "",
                        }
                    )
                    if len(results) >= limit:
                        break
                return results
        except Exception:
            logger.warning("awslabs/mcp fetch failed", exc_info=True)
            return []

    # ── PulseMCP ─────────────────────────────────────────────────
    #
    # Aggregator sub-registry; maps visitorsEstimate → stars for ranking.
    # Other services can merge its popularity signal into same-named items.

    async def _search_pulsemcp(self, query: str, limit: int) -> list[dict]:
        try:
            params: dict[str, Any] = {
                "count_per_page": min(limit, 200),
            }
            if query:
                params["query"] = query
            async with _PULSEMCP_SEM, httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{PULSEMCP_API}/servers", params=params)
                if resp.status_code != 200:
                    logger.warning(
                        "PulseMCP returned %d", resp.status_code
                    )
                    return []
                data = resp.json()
                servers = data.get("servers", [])
                results: list[dict] = []
                for s in servers:
                    name = s.get("name", "")
                    if not name:
                        continue
                    visitors = int(
                        s.get("visitorsEstimate")
                        or s.get("visitors_estimate")
                        or 0
                    )
                    gh_stars = int(
                        s.get("githubStars") or s.get("github_stars") or 0
                    )
                    results.append(
                        {
                            "id": f"pulsemcp:{name.lower()}",
                            "name": name.lower(),
                            "display_name": s.get("display_name", name),
                            "description": (
                                s.get("shortDescription")
                                or s.get("short_description")
                                or s.get("description", "")
                                or ""
                            ),
                            "source_registry": "pulsemcp",
                            "repository_url": s.get(
                                "source_code_url"
                            ) or s.get("sourceCodeUrl", ""),
                            "transport": "stdio",
                            "endpoint_url": "",
                            "install_command": "",
                            "categories": s.get("categories", []) or [],
                            "tools": [],
                            "tool_count": int(s.get("tool_count") or 0),
                            "stars": visitors,
                            "popularity_github_stars": gh_stars,
                            "verified": bool(s.get("verified")),
                            "icon_url": s.get("icon_url") or s.get("iconUrl", ""),
                        }
                    )
                    if len(results) >= limit:
                        break
                return results
        except Exception:
            logger.warning("PulseMCP fetch failed", exc_info=True)
            return []
