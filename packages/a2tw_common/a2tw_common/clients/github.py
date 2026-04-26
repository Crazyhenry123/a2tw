"""Shared GitHub API helpers.

Lifted from services/credential/app/services/skill_catalog.py so all clients
that hit the GitHub API can share the same auth + headers.
"""

import os

GITHUB_API = "https://api.github.com"
GITHUB_RAW = "https://raw.githubusercontent.com"


def github_token() -> str:
    return os.environ.get("GITHUB_TOKEN", "")


def github_headers() -> dict[str, str]:
    """Return GitHub API headers with auth token if available.

    Unauthenticated: 60 req/hr. Authenticated: 5000 req/hr.
    """
    headers: dict[str, str] = {"Accept": "application/vnd.github.v3+json"}
    token = github_token()
    if token:
        headers["Authorization"] = f"token {token}"
    return headers
