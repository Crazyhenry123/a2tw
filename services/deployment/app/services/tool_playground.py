"""Tool execution playground — dept-admin workstation Phase 5.

Given a ``tools.tool_lambda_deployments`` row (Phase 4 output), invoke the
deployed Lambda synchronously with a dept-admin-supplied JSON payload and
return:

  * the response body (Lambda's own JSON result)
  * the execution log tail (pulled from the invoke's ``LogResult`` header —
    no extra CloudWatch API calls needed for MVP)
  * duration + billed duration + memory used

Persisted as a ``tools.tool_test_runs`` row so the UI can show history and
so auditors have a record.

Security notes:
  * Dept scope is enforced by the router via ``_assert_deployment_dept_scope``.
  * Lambda function name is resolved from the deployment row — the dept admin
    never supplies it directly.
  * Payload size capped at 256 KiB (below Lambda's 6 MiB sync limit, above the
    DB CHECK of 262144 so the DB never sees a too-large payload).
  * Invoke timeout capped at 60 s wall-clock even if Lambda is configured for
    longer; prevents a rogue tool from pinning a uvicorn worker.
  * We use ``LogType='Tail'`` which returns the last 4 KiB of logs inside the
    invoke response — no separate ``logs:FilterLogEvents`` call required,
    keeping the blast radius small.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import uuid
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, ReadTimeoutError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.aws_arn_guard import sanitize_aws_error
from app.config import settings

logger = logging.getLogger(__name__)

# Lambda function ARN pattern for dept-admin tools. The IAM task role already
# restricts Invoke to a2tw-dept-tool-*, but re-checking here is defense in
# depth against DB poisoning and gives clearer errors than AWS AccessDenied.
_DEPT_TOOL_LAMBDA_ARN_RE = re.compile(
    r"^arn:aws:lambda:[a-z0-9-]+:\d{12}:function:a2tw-dept-tool-[A-Za-z0-9_-]+$"
)

# Control characters that can corrupt UI rendering or log consumers. Keep
# newlines/tabs — they're legitimate in log output.
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")

# tools.test_run_status enum values. Hardcoding breaks if the migration
# extends the enum; keep these in sync with migration 020.
STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"
STATUS_TIMED_OUT = "timed_out"

# Invoke wall-clock cap. Lambda max is 900 s but that would tie up a uvicorn
# worker for 15 min per test — not acceptable. 60 s is more than enough for a
# playground flow; dept admins can still use longer timeouts in prod invokes.
INVOKE_TIMEOUT_SECONDS = 60

# Max JSON payload size (bytes). Lambda sync limit is 6 MiB, but the DB CHECK
# on tools.tool_test_runs.request_payload uses pg_column_size <= 262144 (256
# KiB). JSONB storage is usually <= the JSON text length for simple payloads
# but can exceed it for many-keyed dicts due to per-key overhead; cap the
# input at 240 KiB so we're safely under the DB ceiling with room for JSONB
# headers.
MAX_PAYLOAD_BYTES = 240 * 1024

_BOTO_CONFIG = Config(
    retries={"max_attempts": 0, "mode": "standard"},  # single attempt; no auto-retry
    connect_timeout=5,
    # Intentionally < INVOKE_TIMEOUT_SECONDS: asyncio.wait_for cancels the
    # coroutine but NOT the underlying executor thread, so if we relied on
    # wait_for alone the boto3 socket would keep running in the background
    # until the full Lambda timeout. Having boto3's read_timeout fire first
    # means the socket is torn down and the thread returns promptly.
    # Floor at 5s so a future accidental lowering of INVOKE_TIMEOUT_SECONDS
    # can't produce a negative / zero read_timeout.
    read_timeout=max(INVOKE_TIMEOUT_SECONDS - 5, 5),
)


class ToolPlaygroundError(Exception):
    """User-safe playground error. Message surfaced as HTTP 400."""


class ToolPlaygroundService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        region: str | None = None,
        lambda_client: Any | None = None,
    ) -> None:
        self.session = session
        self.region = region or settings.bedrock_region
        self._lambda = lambda_client or boto3.client(
            "lambda", region_name=self.region, config=_BOTO_CONFIG
        )

    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))

    async def invoke(
        self,
        *,
        deployment_id: str,
        payload: dict,
        invoked_by: str,
    ) -> dict:
        """Synchronous Lambda invoke + persist a tool_test_runs row.

        ``payload`` must be a JSON-serializable dict. We serialize here, cap
        the bytes, then hand the bytes to boto3. Lambda returns the result
        payload + (because ``LogType='Tail'``) a base64 blob of the tail logs.
        """
        # Load the deployment; reject if it's not in a usable state.
        row = (
            await self.session.execute(
                text(
                    "SELECT id, tool_id, status, lambda_function_name, lambda_function_arn"
                    " FROM tools.tool_lambda_deployments WHERE id = :id"
                ),
                {"id": deployment_id},
            )
        ).mappings().first()
        if not row:
            raise ToolPlaygroundError("deployment not found")
        if row["status"] != STATUS_SUCCEEDED or not row["lambda_function_arn"]:
            raise ToolPlaygroundError(
                f"deployment is {row['status']}; can only invoke succeeded deployments"
            )
        # Defense in depth: verify the ARN matches the a2tw-dept-tool-* naming
        # convention before handing it to boto3. IAM will reject anything
        # outside this pattern, but we catch it earlier with a clearer error
        # and avoid a wasted Invoke call on DB-poisoned rows.
        if not _DEPT_TOOL_LAMBDA_ARN_RE.match(row["lambda_function_arn"]):
            logger.warning(
                "Deployment %s has non-conforming lambda_function_arn; refusing invoke",
                deployment_id,
            )
            raise ToolPlaygroundError(
                "deployment ARN does not match dept-tool naming convention"
            )

        # Serialize + cap payload BEFORE writing a test_run row so we don't
        # leave orphaned 'running' rows on validation failures.
        try:
            payload_bytes = json.dumps(payload).encode("utf-8")
        except (TypeError, ValueError) as e:
            raise ToolPlaygroundError(f"payload is not JSON-serializable: {e}") from e
        if len(payload_bytes) > MAX_PAYLOAD_BYTES:
            raise ToolPlaygroundError(
                f"payload {len(payload_bytes)} bytes exceeds {MAX_PAYLOAD_BYTES} cap"
            )

        test_run_id = str(uuid.uuid4())
        # Persist 'running' row so a timed-out invoke still leaves audit trail.
        await self.session.execute(
            text(
                "INSERT INTO tools.tool_test_runs"
                " (id, tool_id, deployment_id, invoked_by, request_payload, status)"
                " VALUES (:id, :tid, :did, :by, CAST(:rp AS jsonb),"
                "  CAST(:st AS tools.test_run_status))"
            ),
            {
                "id": test_run_id,
                "tid": str(row["tool_id"]),
                "did": deployment_id,
                "by": invoked_by,
                "rp": payload_bytes.decode("utf-8"),
                "st": STATUS_RUNNING,
            },
        )
        await self.session.commit()

        # Invoke. ``asyncio.wait_for`` provides the wall-clock cap — boto3's
        # read_timeout is a fallback. Either trip maps to 'timed_out'.
        function_identifier = row["lambda_function_arn"]
        try:
            resp = await asyncio.wait_for(
                self._run(
                    self._lambda.invoke,
                    FunctionName=function_identifier,
                    InvocationType="RequestResponse",
                    LogType="Tail",
                    Payload=payload_bytes,
                ),
                timeout=INVOKE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            await self._finalize_failed(
                test_run_id,
                status=STATUS_TIMED_OUT,
                error_type="TimeoutError",
                error_message=f"invoke exceeded {INVOKE_TIMEOUT_SECONDS}s wall-clock",
            )
            raise ToolPlaygroundError(
                f"invoke timed out after {INVOKE_TIMEOUT_SECONDS}s"
            )
        except ReadTimeoutError:
            await self._finalize_failed(
                test_run_id,
                status=STATUS_TIMED_OUT,
                error_type="ReadTimeoutError",
                error_message="boto3 socket read timeout",
            )
            raise ToolPlaygroundError("invoke socket timed out")
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "ClientError")
            msg = sanitize_aws_error(e.response.get("Error", {}).get("Message", str(e)))
            await self._finalize_failed(
                test_run_id, status=STATUS_FAILED, error_type=code, error_message=msg,
            )
            raise ToolPlaygroundError(f"invoke failed: {code}: {msg}") from e

        # Parse response. Lambda's Invoke returns:
        #   StatusCode: int (202/200 on success)
        #   FunctionError: 'Handled' | 'Unhandled' (present on error only)
        #   LogResult: base64 of tail logs (present when LogType=Tail)
        #   Payload: StreamingBody with JSON response (or error envelope)
        status_code = resp.get("StatusCode", 0)
        function_error = resp.get("FunctionError")
        log_tail = _decode_log_tail(resp.get("LogResult"))
        # Initialize body_bytes before the try so the except branch can always
        # reference it safely — resp["Payload"].read() can itself raise on a
        # corrupted StreamingBody, leaving the name unbound otherwise.
        body_bytes: bytes = b""
        try:
            body_bytes = resp["Payload"].read()
            body = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            body = {"raw": body_bytes[:4096].decode("utf-8", errors="replace") if body_bytes else ""}

        # Lambda doesn't return duration / billed / memory in the invoke
        # response — they're only in the REPORT line of the CloudWatch log.
        # Parse it out of the log tail (cheap, no extra API call).
        duration_ms, billed_ms, memory_mb = _parse_report_line(log_tail)

        final_status = STATUS_SUCCEEDED if not function_error and status_code < 300 else STATUS_FAILED
        error_type = function_error if function_error else None
        error_message = None
        if function_error and isinstance(body, dict):
            error_message = str(body.get("errorMessage") or body.get("message") or body)[:4000]

        # Defensive: Lambda JSON parse above can produce values whose
        # python-serialization later fails (rare, but e.g. a floating inf
        # that came through json via a custom decoder). Fall back to an
        # error envelope so the DB write never 500s.
        try:
            response_payload_json = json.dumps(body)
        except (TypeError, ValueError):
            response_payload_json = json.dumps({"error": "response_not_serializable"})

        await self.session.execute(
            text(
                "UPDATE tools.tool_test_runs"
                " SET status = CAST(:st AS tools.test_run_status),"
                "     response_payload = CAST(:rp AS jsonb),"
                "     log_tail = :log,"
                "     error_type = :et,"
                "     error_message = :em,"
                "     duration_ms = :dur,"
                "     billed_duration_ms = :bd,"
                "     memory_used_mb = :mem,"
                "     completed_at = NOW()"
                " WHERE id = :id"
            ),
            {
                "id": test_run_id,
                "st": final_status,
                "rp": response_payload_json,
                "log": log_tail,
                "et": error_type,
                "em": error_message,
                "dur": duration_ms,
                "bd": billed_ms,
                "mem": memory_mb,
            },
        )
        await self.session.commit()

        return {
            "id": test_run_id,
            "deployment_id": deployment_id,
            "status": final_status,
            "status_code": status_code,
            "function_error": function_error,
            "response": body,
            "log_tail": log_tail,
            "duration_ms": duration_ms,
            "billed_duration_ms": billed_ms,
            "memory_used_mb": memory_mb,
        }

    async def list_runs(self, *, deployment_id: str, limit: int = 20) -> list[dict]:
        """Return the most-recent N test runs for a deployment (for the UI history)."""
        rows = (
            await self.session.execute(
                text(
                    "SELECT id, status, duration_ms, memory_used_mb, error_type,"
                    " started_at, completed_at"
                    " FROM tools.tool_test_runs"
                    " WHERE deployment_id = :did"
                    " ORDER BY started_at DESC"
                    " LIMIT :lim"
                ),
                {"did": deployment_id, "lim": min(limit, 100)},
            )
        ).mappings().all()
        return [
            {
                "id": str(r["id"]),
                "status": r["status"],
                "duration_ms": r["duration_ms"],
                "memory_used_mb": r["memory_used_mb"],
                "error_type": r["error_type"],
                "started_at": r["started_at"].isoformat(),
                "completed_at": r["completed_at"].isoformat() if r["completed_at"] else None,
            }
            for r in rows
        ]

    async def get_run(self, *, run_id: str) -> dict | None:
        row = (
            await self.session.execute(
                text(
                    "SELECT id, tool_id, deployment_id, invoked_by, request_payload,"
                    " response_payload, log_tail, status, error_type, error_message,"
                    " duration_ms, billed_duration_ms, memory_used_mb,"
                    " started_at, completed_at"
                    " FROM tools.tool_test_runs WHERE id = :id"
                ),
                {"id": run_id},
            )
        ).mappings().first()
        if not row:
            return None
        return {
            "id": str(row["id"]),
            "tool_id": str(row["tool_id"]),
            "deployment_id": str(row["deployment_id"]),
            "invoked_by": str(row["invoked_by"]),
            "request_payload": row["request_payload"],
            "response_payload": row["response_payload"],
            "log_tail": row["log_tail"],
            "status": row["status"],
            "error_type": row["error_type"],
            "error_message": row["error_message"],
            "duration_ms": row["duration_ms"],
            "billed_duration_ms": row["billed_duration_ms"],
            "memory_used_mb": row["memory_used_mb"],
            "started_at": row["started_at"].isoformat(),
            "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None,
        }

    # ------------------------------------------------------------------
    # Internal: mark a row failed on early error so we don't leave zombies.
    # ------------------------------------------------------------------
    async def _finalize_failed(
        self,
        test_run_id: str,
        *,
        status: str,
        error_type: str,
        error_message: str,
    ) -> None:
        await self.session.execute(
            text(
                "UPDATE tools.tool_test_runs"
                " SET status = CAST(:st AS tools.test_run_status),"
                "     error_type = :et,"
                "     error_message = :em,"
                "     completed_at = NOW()"
                " WHERE id = :id"
            ),
            {"id": test_run_id, "st": status, "et": error_type, "em": error_message},
        )
        await self.session.commit()


# ---------------------------------------------------------------------------
# Log tail parsing
# ---------------------------------------------------------------------------


def _decode_log_tail(log_result_b64: str | None) -> str | None:
    """``LogType='Tail'`` returns up to 4 KiB of base64-encoded logs.

    Strips ANSI control chars (except newline/tab/CR) before returning so the
    log tail can't smuggle terminal escapes or null bytes into the DB / UI.
    The UI is still responsible for HTML escaping on render.

    WARNING: log output is dept-admin-controlled — a dept admin's Lambda can
    ``print()`` arbitrary data (including customer PII the tool processed). The
    UI MUST render ``log_tail`` as plain text, show a "test logs may contain
    sensitive data" banner, and honor retention policy on tool_test_runs.
    """
    if not log_result_b64:
        return None
    try:
        raw = base64.b64decode(log_result_b64).decode("utf-8", errors="replace")
    except Exception:
        logger.warning("Failed to decode Lambda log tail", exc_info=True)
        return None
    return _CONTROL_CHAR_RE.sub("", raw)


def _parse_report_line(log_tail: str | None) -> tuple[int | None, int | None, int | None]:
    """Extract Duration / Billed Duration / Memory Used from Lambda's REPORT line.

    Example:
      REPORT RequestId: x  Duration: 12.34 ms  Billed Duration: 13 ms  Memory Size: 512 MB  Max Memory Used: 67 MB
    """
    if not log_tail:
        return None, None, None
    duration: int | None = None
    billed: int | None = None
    mem: int | None = None
    for line in log_tail.splitlines():
        if not line.startswith("REPORT "):
            continue
        # Naive parse — Lambda's format is stable.
        for chunk in line.split("\t"):
            chunk = chunk.strip()
            if chunk.startswith("Duration:") and duration is None:
                duration = _parse_ms_number(chunk[len("Duration:"):])
            elif chunk.startswith("Billed Duration:"):
                billed = _parse_ms_number(chunk[len("Billed Duration:"):])
            elif chunk.startswith("Max Memory Used:"):
                mem = _parse_mb_number(chunk[len("Max Memory Used:"):])
        break
    return duration, billed, mem


# Sanity caps on REPORT line numbers — Lambda's real-world values stay well
# under these. If we see anything larger, assume corrupted log and store NULL.
_MAX_REPORT_MS = 15 * 60 * 1000  # 15 min (Lambda's max runtime) + margin
_MAX_REPORT_MB = 10240            # Lambda memory cap


def _parse_ms_number(s: str) -> int | None:
    """Parse ' 12.34 ms' → 12, ' 13 ms' → 13. None on any hiccup.

    Catches OverflowError / NaN / inf: a rogue Lambda could print
    ``Duration: inf ms``; ``float()`` would succeed but ``int(float('inf'))``
    raises OverflowError. Also rejects numbers beyond Lambda's real max
    runtime so an absurd value can't slip into the INTEGER column.
    """
    try:
        v = float(s.strip().split()[0])
        if v != v or v == float("inf") or v == float("-inf"):  # NaN / inf
            return None
        n = int(v)
        if n < 0 or n > _MAX_REPORT_MS:
            return None
        return n
    except (ValueError, IndexError, OverflowError):
        return None


def _parse_mb_number(s: str) -> int | None:
    """Parse ' 67 MB' → 67. None on any hiccup."""
    try:
        n = int(s.strip().split()[0])
        if n < 0 or n > _MAX_REPORT_MB:
            return None
        return n
    except (ValueError, IndexError, OverflowError):
        return None
