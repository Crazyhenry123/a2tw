"""Unit tests for the package-repair tool belt (Phase 5.1a).

Four inspect tools are real; they hit the deployment service via
httpx. We stub httpx.AsyncClient with a response-returning monkey
so the tests don't need a running service. Seven non-inspect tools
are expected to raise NotImplementedError pointing at Phase 5.1b or
5.3 — test that they do, so a future partial landing can't silently
pass the gate.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.expert_engine.tools import package_write as pw  # noqa: E402


# ── Test fixtures ────────────────────────────────────────────────


def _ctx(package_id: str = "pkg-abc") -> pw.ToolContext:
    return pw.ToolContext.of(
        package_id=package_id,
        user_id="user-1",
        workspace_id="ws-1",
        auth_headers={"X-Dev-User-Id": "user-1"},
    )


class _FakeTransport(httpx.MockTransport):
    """httpx MockTransport subclass that captures calls for inspection."""

    def __init__(self, handler):
        super().__init__(handler)
        self.calls: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return super().handle_request(request)


@pytest.fixture
def mock_deployment(monkeypatch):
    """Stub httpx.AsyncClient to route every request through a
    handler the test supplies. Returns the handler-setter so each
    test defines its own canned response shape."""

    _handler = {"fn": lambda request: httpx.Response(500)}

    def _set(handler):
        _handler["fn"] = handler

    original = httpx.AsyncClient

    class _PatchedClient(original):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(
                lambda req: _handler["fn"](req)
            )
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _PatchedClient)
    return _set


# ── get_package_tree ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_package_tree_happy(mock_deployment):
    files = [{"path": "src/entry_point.py", "checksum": "sha256:x"}]

    def handler(request):
        assert request.url.path == "/api/v1/packages/pkg-abc"
        return httpx.Response(200, json={"manifest": {"files": files}})

    mock_deployment(handler)
    out = await pw.get_package_tree(_ctx())
    assert out["ok"] is True
    assert out["package_id"] == "pkg-abc"
    assert out["files"] == files
    assert out["file_count"] == 1


@pytest.mark.asyncio
async def test_get_package_tree_http_error(mock_deployment):
    def handler(request):
        return httpx.Response(404, json={"detail": "no such package"})

    mock_deployment(handler)
    out = await pw.get_package_tree(_ctx())
    assert out["ok"] is False
    assert out["status"] == 404


# ── read_file ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_read_file_happy(mock_deployment):
    def handler(request):
        assert request.url.path.endswith("/files/src/entry_point.py")
        return httpx.Response(200, content=b"import logging\n")

    mock_deployment(handler)
    out = await pw.read_file(_ctx(), "src/entry_point.py")
    assert out["ok"] is True
    assert out["content"] == "import logging\n"
    assert out["truncated"] is False


@pytest.mark.asyncio
async def test_read_file_truncates_large_content(mock_deployment):
    big = b"x" * 100_000

    def handler(request):
        return httpx.Response(200, content=big)

    mock_deployment(handler)
    out = await pw.read_file(_ctx(), "src/big.py", max_bytes=1024)
    assert out["ok"] is True
    assert out["truncated"] is True
    assert len(out["content"]) == 1024


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_path", [
    "src/../../../etc/passwd",      # .. segments
    "/etc/passwd",                   # absolute
    "src\\..\\evil",                 # backslashes
    "src//double",                   # double slash, non-normalized
    "src/./relative",                # . segment, non-normalized
    "..",                            # bare ..
])
async def test_read_file_rejects_invalid_paths(bad_path):
    """No HTTP call should be made — rejected at input. Reviewer
    P5.1a-M1 asked for a tighter check than a substring match."""
    out = await pw.read_file(_ctx(), bad_path)
    assert out["ok"] is False, f"accepted invalid path: {bad_path!r}"
    assert "invalid" in out["error"].lower() or "non-normalized" in out["error"].lower()


@pytest.mark.asyncio
async def test_read_file_non_utf8(mock_deployment):
    def handler(request):
        return httpx.Response(200, content=b"\xff\xfe\x00not-text")

    mock_deployment(handler)
    out = await pw.read_file(_ctx(), "src/binary.py")
    assert out["ok"] is False
    assert "not UTF-8" in out["error"]


# ── get_resolver_findings ───────────────────────────────────────


@pytest.mark.asyncio
async def test_get_resolver_findings_happy(mock_deployment):
    errors = [
        {"skill_ref": "pdf", "reason": "not_uuid", "hint": "...",
         "agent_name": "writer"},
    ]

    def handler(request):
        return httpx.Response(200, json={
            "manifest": {"skill_authorization_errors": errors},
        })

    mock_deployment(handler)
    out = await pw.get_resolver_findings(_ctx())
    assert out["ok"] is True
    assert out["count"] == 1
    assert out["errors"] == errors


@pytest.mark.asyncio
async def test_get_resolver_findings_empty_when_manifest_lacks_key(
    mock_deployment,
):
    def handler(request):
        return httpx.Response(200, json={"manifest": {}})

    mock_deployment(handler)
    out = await pw.get_resolver_findings(_ctx())
    assert out["ok"] is True
    assert out["count"] == 0
    assert out["errors"] == []


# ── get_validator_findings ──────────────────────────────────────


@pytest.mark.asyncio
async def test_get_validator_findings_happy(mock_deployment):
    errors = [
        {"path": "src/x.py", "rule": "py_compile", "message": "bad", "line": 3},
    ]

    def handler(request):
        return httpx.Response(200, json={
            "manifest": {"validation_errors": errors},
        })

    mock_deployment(handler)
    out = await pw.get_validator_findings(_ctx())
    assert out["ok"] is True
    assert out["count"] == 1
    assert out["errors"] == errors


# ── 5.1b + 5.3 stubs all raise NotImplementedError loudly ──────


@pytest.mark.asyncio
async def test_remaining_stubs_raise_with_phase_hint():
    """Tools not yet implemented must raise NotImplementedError with
    a hint naming the phase that lands them. CI tools + escalate_to_user
    are still stubs; escalate_to_admin landed in 5.1c."""
    ctx = _ctx()
    stubs = [
        (pw.ci_session_create, (ctx,), "5.3"),
        (pw.ci_run_package, (ctx, "sess-1", {}), "5.3"),
        (pw.ci_assert_output, (ctx, "sess-1", "x"), "5.3"),
        (pw.ci_session_close, (ctx, "sess-1"), "5.3"),
        (pw.escalate_to_user, (ctx, "q", ["a", "b"]), "5.1b"),
    ]
    for fn, args, expected_phase in stubs:
        with pytest.raises(NotImplementedError) as exc:
            await fn(*args)
        assert expected_phase in str(exc.value), (
            f"{fn.__name__}: expected hint mentioning {expected_phase!r}, "
            f"got {exc.value!r}"
        )


# ── ToolContext immutability (reviewer P5.1a-H1 fix) ────────────


def test_tool_context_is_frozen():
    ctx = _ctx()
    with pytest.raises((AttributeError, Exception)):
        ctx.package_id = "pkg-other"  # type: ignore[misc]


def test_tool_context_auth_headers_is_read_only_mapping():
    """Frozen dataclass protects attribute reassignment but does NOT
    block mutation of a mutable value. auth_headers is now exposed
    via a MappingProxyType property so a buggy tool can't inject a
    header that propagates to subsequent tools in the same turn."""
    ctx = _ctx()
    # Reading works
    assert ctx.auth_headers["X-Dev-User-Id"] == "user-1"
    # Writing raises
    with pytest.raises(TypeError):
        ctx.auth_headers["X-Evil"] = "pwned"  # type: ignore[index]


def test_tool_context_of_copies_input_dict():
    """Callers must not be able to mutate the source dict after
    construction and have it affect the ctx."""
    source = {"X-Dev-User-Id": "user-1"}
    ctx = pw.ToolContext.of(
        package_id="pkg", user_id="u", workspace_id="w",
        auth_headers=source,
    )
    source["X-Injected"] = "evil"
    assert "X-Injected" not in ctx.auth_headers


# ── Phase 5.1b: get_proposal / patch_proposal / swap_skill / rebuild ──


class _FakeRow(dict):
    def __getitem__(self, k):
        return super().__getitem__(k)


class _FakeResult:
    def __init__(self, rows: list[dict], rowcount: int | None = None):
        self._rows = rows
        # Mirrors asyncpg / sqlalchemy result.rowcount. For SELECTs
        # FakeSession leaves it None; for UPDATEs default to 1 (happy
        # path) but tests can pass 0 to simulate a concurrent-edit miss.
        self.rowcount = rowcount if rowcount is not None else 1

    def mappings(self):
        return self

    def first(self):
        return _FakeRow(self._rows[0]) if self._rows else None


class _FakeDBSession:
    """Minimal async session stub — one dict of canned SELECT rows keyed
    on SQL substring, a captured log of every execute call.

    ``update_rowcount`` lets a test simulate a concurrent-edit miss on
    UPDATEs (rowcount=0 means the WHERE didn't match).
    """

    def __init__(
        self,
        select_rows: dict[str, list[dict]] | None = None,
        update_rowcount: int = 1,
    ):
        self._select_rows = select_rows or {}
        self._update_rowcount = update_rowcount
        self.executed: list[tuple[str, dict]] = []
        self.committed = 0
        self.rolled_back = 0

    async def execute(self, stmt, params: dict | None = None):
        sql = str(stmt)
        self.executed.append((sql, params or {}))
        # Prefer the needle-match dispatch first (SELECT path).
        for needle, rows in self._select_rows.items():
            if needle in sql:
                return _FakeResult(rows)
        # No match → probably an UPDATE / DELETE. Return an empty
        # result with the configured rowcount.
        return _FakeResult([], rowcount=self._update_rowcount)

    async def commit(self):
        self.committed += 1

    async def rollback(self):
        self.rolled_back += 1


def _ctx_with_db(
    db: _FakeDBSession, proposal_id: str = "prop-1",
) -> pw.ToolContext:
    return pw.ToolContext.of(
        package_id="pkg-abc",
        user_id="user-1",
        workspace_id="ws-1",
        auth_headers={"X-Dev-User-Id": "user-1"},
        proposal_id=proposal_id,
        db_session=db,  # type: ignore[arg-type]
    )


_SAMPLE_BODY = {
    "schema_version": "v2",
    "agents": [
        {"name": "writer", "role": "executor", "skills": ["pdf", "docx"]},
        {"name": "reviewer", "role": "executor", "skills": ["pdf"]},
    ],
    "topology": {"type": "single", "entry_agent": "writer"},
    "runtime_config": {"timeout_seconds": 900},
}


# get_proposal


@pytest.mark.asyncio
async def test_get_proposal_happy():
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1,
            "created_at": "2026-04-25T00:00:00Z",
        }],
    })
    out = await pw.get_proposal(_ctx_with_db(db))
    assert out["ok"] is True
    assert out["proposal_id"] == "prop-1"
    assert out["body"]["agents"][0]["name"] == "writer"


@pytest.mark.asyncio
async def test_get_proposal_not_found():
    db = _FakeDBSession({})
    out = await pw.get_proposal(_ctx_with_db(db))
    assert out["ok"] is False
    assert "not found" in out["error"]


@pytest.mark.asyncio
async def test_get_proposal_no_db_session():
    ctx = pw.ToolContext.of(
        package_id="p", user_id="u", workspace_id="w",
        auth_headers={}, proposal_id="prop-1",
    )
    out = await pw.get_proposal(ctx)
    assert out["ok"] is False
    assert "no db session" in out["error"]


@pytest.mark.asyncio
async def test_get_proposal_architecture_as_string_is_parsed():
    """asyncpg may surface JSONB as str in some codec paths. Defense."""
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": '{"agents": [], "schema_version": "v2"}',
            "version": 1, "created_at": "t",
        }],
    })
    out = await pw.get_proposal(_ctx_with_db(db))
    assert out["ok"] is True
    assert out["body"]["agents"] == []


# patch_proposal


@pytest.mark.asyncio
async def test_patch_proposal_happy():
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    ops = [{
        "op": "replace",
        "path": "/agents/0/skills/0",
        "value": "00000000-0000-0000-0000-000000000001",
    }]
    out = await pw.patch_proposal(ctx, ops)
    assert out["ok"] is True
    assert out["ops_applied"] == 1
    # Verify the new body carries the patched value.
    assert out["body"]["agents"][0]["skills"][0] == "00000000-0000-0000-0000-000000000001"
    assert db.committed == 1


@pytest.mark.asyncio
async def test_patch_proposal_rejects_forbidden_path():
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    ops = [{
        "op": "replace",
        "path": "/runtime_config/network_mode",
        "value": "PUBLIC",
    }]
    out = await pw.patch_proposal(ctx, ops)
    assert out["ok"] is False
    assert "forbidden" in out["error"]
    # DB untouched — no UPDATE ran.
    assert db.committed == 0


@pytest.mark.asyncio
async def test_patch_proposal_rejects_invalid_op_shape():
    db = _FakeDBSession({})
    ctx = _ctx_with_db(db)
    out = await pw.patch_proposal(ctx, [{"op": "replace"}])  # missing path
    assert out["ok"] is False
    assert "path" in out["error"]


@pytest.mark.asyncio
async def test_patch_proposal_handles_jsonpatch_failure():
    """If the ops don't apply (e.g. path doesn't exist), surface the
    error as data — no DB write."""
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    ops = [{
        "op": "replace",
        "path": "/nonexistent/path",
        "value": "x",
    }]
    out = await pw.patch_proposal(ctx, ops)
    assert out["ok"] is False
    assert "did not apply" in out["error"]
    assert db.committed == 0


# swap_skill


@pytest.mark.asyncio
async def test_swap_skill_replaces_all_occurrences():
    """'pdf' appears twice (writer agent + reviewer agent). Swap
    should produce 2 patch ops and replace both."""
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    new_uuid = "00000000-0000-0000-0000-000000000001"
    out = await pw.swap_skill(
        ctx, old_ref="pdf", new_uuid=new_uuid,
        rationale="replace legacy pdf slug",
    )
    assert out["ok"] is True
    assert out["occurrences_replaced"] == 2
    assert out["rationale"] == "replace legacy pdf slug"


@pytest.mark.asyncio
async def test_swap_skill_no_occurrences_returns_error():
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    out = await pw.swap_skill(
        ctx, old_ref="not_there", new_uuid="x",
        rationale="r",
    )
    assert out["ok"] is False
    assert "no occurrences" in out["error"]


# rebuild_package


@pytest.mark.asyncio
async def test_rebuild_package_happy(mock_deployment):
    def handler(request):
        assert request.url.path == "/api/v1/packages/build"
        assert request.method == "POST"
        body = json.loads(request.content)
        assert body["proposal_id"] == "prop-1"
        return httpx.Response(201, json={
            "pkg_id": "pkg-new", "s3_prefix": "s3://x/packages/pkg-new/",
        })

    mock_deployment(handler)
    ctx = _ctx_with_db(_FakeDBSession())
    out = await pw.rebuild_package(ctx)
    assert out["ok"] is True
    assert out["package_id"] == "pkg-new"


# Reviewer P5.1b fixes — regression guards


@pytest.mark.asyncio
@pytest.mark.parametrize("forbidden_path", [
    "/agents/0/name",
    "/agents/0/role",
    "/agents/0/system_prompt",
    "/agents/0/model_id",
    "/agents",
    "/agents/0",
    "/runtime_config/network_mode",
    "/status",
    "/schema_version",
])
async def test_patch_proposal_blocks_forbidden_agent_fields(forbidden_path):
    """P5.1b-C1: the deny-list must block ANY agent-level mutation
    except the narrow swap_skill allow-pattern. This is the fix for
    the CRITICAL finding on agent name/system_prompt injection."""
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    ops = [{"op": "replace", "path": forbidden_path, "value": "x"}]
    out = await pw.patch_proposal(ctx, ops)
    assert out["ok"] is False
    assert "forbidden" in out["error"]
    assert db.committed == 0


@pytest.mark.asyncio
async def test_patch_proposal_allows_narrow_skill_replace():
    """The one carve-out to the /agents block: replace on a specific
    skill index (what swap_skill uses). This must still pass."""
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    ops = [{"op": "replace", "path": "/agents/0/skills/0", "value": "uuid-x"}]
    out = await pw.patch_proposal(ctx, ops)
    assert out["ok"] is True


@pytest.mark.asyncio
async def test_patch_proposal_blocks_skills_add_and_remove():
    """Add/remove on /agents/N/skills/M shifts indexes — too fragile
    for the repair persona. Only 'replace' is allowed."""
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    for bad_op in ("add", "remove"):
        ops = [{"op": bad_op, "path": "/agents/0/skills/0", "value": "x"}]
        out = await pw.patch_proposal(ctx, ops)
        assert out["ok"] is False, f"{bad_op} on skills index should be forbidden"


@pytest.mark.asyncio
async def test_patch_proposal_optimistic_lock_detects_concurrent_edit():
    """P5.1b-H1: UPDATE with version=expected; rowcount=0 means
    someone else bumped version between our read and write."""
    db = _FakeDBSession(
        select_rows={
            "FROM generator.system_proposals": [{
                "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
                "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
            }],
        },
        update_rowcount=0,   # simulate concurrent edit
    )
    ctx = _ctx_with_db(db)
    ops = [{"op": "replace", "path": "/agents/0/skills/0", "value": "uuid-x"}]
    out = await pw.patch_proposal(ctx, ops)
    assert out["ok"] is False
    assert "concurrent edit" in out["error"]


@pytest.mark.asyncio
async def test_patch_proposal_handles_jsonpointer_failure():
    """P5.1b-H3: invalid JSON Pointer (e.g. bracket syntax) raises
    JsonPointerException from jsonpointer, not JsonPatchException.
    The widened except clause must catch both — this pins that."""
    db = _FakeDBSession({
        "FROM generator.system_proposals": [{
            "id": "prop-1", "workspace_id": "ws-1", "status": "draft",
            "architecture": _SAMPLE_BODY, "version": 1, "created_at": "t",
        }],
    })
    ctx = _ctx_with_db(db)
    # Path to a key that doesn't exist on the root object — jsonpointer
    # raises JsonPointerException here, not JsonPatchException.
    ops = [{"op": "replace", "path": "/totally_absent_field", "value": "x"}]
    out = await pw.patch_proposal(ctx, ops)
    assert out["ok"] is False
    assert "did not apply" in out["error"]
    assert db.committed == 0


@pytest.mark.asyncio
async def test_rebuild_package_timeout_returns_reconcile_note(monkeypatch):
    """P5.1b-H2 follow-up: on httpx.TimeoutException the tool must
    return a structured error with a note telling the harness to
    reconcile state — server may have completed the build."""

    class _TimingOutClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **kw):
            raise httpx.TimeoutException("simulated slow gateway")

    monkeypatch.setattr(httpx, "AsyncClient", _TimingOutClient)
    ctx = _ctx_with_db(_FakeDBSession())
    out = await pw.rebuild_package(ctx)
    assert out["ok"] is False
    assert "timed out" in out["error"]
    # Harness-facing hint must be present so callers know to reconcile.
    assert "note" in out
    assert "reconcile" in out["note"].lower() or "re-read" in out["note"].lower()


@pytest.mark.asyncio
async def test_rebuild_package_surfaces_422_findings(mock_deployment):
    """The interesting case: the agent needs the new findings to
    decide what to patch next."""
    def handler(request):
        return httpx.Response(422, json={
            "detail": {
                "message": "Package build failed: 2 skill authorization error(s)",
                "errors": [
                    {"skill_ref": "docx", "reason": "not_uuid",
                     "hint": "...", "agent_name": "writer"},
                ],
                "validation_errors": [],
            }
        })

    mock_deployment(handler)
    ctx = _ctx_with_db(_FakeDBSession())
    out = await pw.rebuild_package(ctx)
    assert out["ok"] is False
    assert out["status"] == 422
    assert len(out["authorization_errors"]) == 1
    assert out["authorization_errors"][0]["skill_ref"] == "docx"


# ── escalate_to_admin ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_escalate_to_admin_happy(mock_deployment):
    """The escalate tool POSTs to audit-governance with a pinned body
    shape. Captures the request so we lock in the contract."""
    captured: dict = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["body"] = request.content.decode() if request.content else ""
        return httpx.Response(201, json={
            "id": "esc-1",
            "status": "open",
            "already_open": False,
            "created_at": "2026-04-27T12:00:00+00:00",
        })

    mock_deployment(handler)
    out = await pw.escalate_to_admin(
        pw.ToolContext.of(
            package_id="pkg-abc",
            user_id="user-1",
            workspace_id="ws-1",
            proposal_id="prop-1",
            auth_headers={"X-Dev-User-Id": "user-1"},
        ),
        reason="not_approved",
        summary="pdf skill not approved yet",
        residual_findings=[{"skill_ref": "pdf", "reason": "not_approved"}],
        suggested_action="Ask skill owner to submit pdf for approval.",
    )
    assert out["ok"] is True
    assert out["escalation_id"] == "esc-1"
    assert out["already_open"] is False
    # Must hit the governance route, not the deployment route.
    assert "/package-escalations" in captured["url"]
    # Body carries the context + payload the route's Pydantic model expects.
    assert "not_approved" in captured["body"]
    assert "pdf skill not approved" in captured["body"]
    assert '"opened_by_agent":true' in captured["body"]


@pytest.mark.asyncio
async def test_escalate_to_admin_idempotent(mock_deployment):
    """Re-entry after a retry should report already_open=True without
    confusing the harness."""
    def handler(request):
        return httpx.Response(201, json={
            "id": "esc-7",
            "status": "open",
            "already_open": True,
        })
    mock_deployment(handler)
    out = await pw.escalate_to_admin(
        pw.ToolContext.of(
            package_id="pkg-abc",
            user_id="user-1",
            workspace_id="ws-1",
            proposal_id="prop-1",
            auth_headers={"X-Dev-User-Id": "user-1"},
        ),
        reason="not_live_in_dept",
        summary="docx not selected for dept",
        residual_findings=[],
        suggested_action="Enable docx for dept Engineering.",
    )
    assert out["ok"] is True
    assert out["already_open"] is True


@pytest.mark.asyncio
async def test_escalate_to_admin_http_error(mock_deployment):
    """Network failures surface as {ok: False} so the harness records
    an escalation_failed transcript entry without crashing."""
    def handler(request):
        return httpx.Response(500, json={"detail": "service unavailable"})
    mock_deployment(handler)
    out = await pw.escalate_to_admin(
        pw.ToolContext.of(
            package_id="pkg-abc",
            user_id="user-1",
            workspace_id="ws-1",
            proposal_id="prop-1",
            auth_headers={"X-Dev-User-Id": "user-1"},
        ),
        reason="other",
        summary="unexpected state",
        residual_findings=[],
        suggested_action="",
    )
    assert out["ok"] is False
    assert "500" in out["error"]
