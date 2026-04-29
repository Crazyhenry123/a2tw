# Playground

## Concept

The Playground is the dept-admin feedback loop that sits between "Lambda
deployed" and "tool wired into an agent". A dept admin picks a succeeded
`tools.tool_lambda_deployments` row, pastes a JSON test payload, clicks
Invoke, and sees the Lambda's response body, a ~4 KiB log tail, and the
runtime metrics (duration / billed duration / max memory used) in one shot.
Phase 3 (session 011) ships it as **synchronous only**: a single boto3
`lambda:Invoke` with `InvocationType='RequestResponse'` and `LogType='Tail'`,
wrapped in an `asyncio.wait_for` deadline so a slow/looping Lambda can't pin a
uvicorn worker. Every invoke — success, failure, or timeout — writes a
`tools.tool_test_runs` row, so auditors and the UI history tab see every
attempt, not just the ones that returned cleanly.

## Data model

Schema `tools`. One row per invoke attempt.

| Table | Purpose | Key columns |
|---|---|---|
| `tools.tool_test_runs` | Playground invoke history | `id`, `tool_id`, `deployment_id`, `invoked_by`, `request_payload` (JSONB), `response_payload` (JSONB), `log_tail` (TEXT), `status` (`tools.test_run_status`), `error_type`, `error_message`, `duration_ms`, `billed_duration_ms`, `memory_used_mb`, `started_at`, `completed_at` |

`status` is the enum `tools.test_run_status` with values `running`,
`succeeded`, `failed`, `timed_out` (migration
`scripts/migrations/020_dept_admin_workstation.sql:255-257`). The table has
a `CHECK pg_column_size(request_payload) <= 262144` (256 KiB) constraint at
`020_dept_admin_workstation.sql:424`; the service caps input at 240 KiB so
the DB never rejects a write it was the service's job to reject first.
Deployment FK is `ON DELETE CASCADE` (line 422) — deleting a deployment
erases its test history.

## Key files

- `services/deployment/app/routers/tool_playground.py` — router. Prefix
  `/tool-playground`, tag `tool-playground`. Mounts four routes, all gated
  by `require_dept_admin` and the dept-scope assertion helpers
  `_assert_deployment_scope` (line 70) / `_assert_run_scope` (line 88).
- `services/deployment/app/services/tool_playground.py` — invoke + log
  parsing. `ToolPlaygroundService.invoke` (line 116), `list_runs` (line
  308), `get_run` (line 336), `_finalize_failed` (line 372),
  `_decode_log_tail` (line 399), `_parse_report_line` (line 421).
- `frontend/packages/api-client/src/hooks/useDeptWorkstation.ts:310-348` —
  `usePlaygroundLimits`, `useInvokeTool`, `useTestRuns`, `useTestRun`. Types
  `TestRunSummary`, `TestRunDetail`, `InvokeResult` at lines 276-308.
- `frontend/packages/user-portal/src/features/dept/DeptWorkstationPage.tsx:645`
  — `Playground()` tab component. Tab registered at line 818.
- `packages/a2tw_common/a2tw_common/aws_arn_guard.py` — `sanitize_aws_error`
  strips ARNs + 12-digit account IDs from boto3 error text before it
  reaches the dept admin.
- `scripts/migrations/020_dept_admin_workstation.sql:402-431` — `tool_test_runs`
  table DDL + indexes.

## API surface

All routes under `/api/v1/tool-playground`. Auth: `require_dept_admin` +
dept scope via the `tool → owner → department` join.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/deployments/{deployment_id}/invoke` | Synchronous Lambda invoke. Body `{payload: dict}` validated by `InvokeBody` — depth cap 50, size cap 240 KiB. Returns `InvokeResult` with `id`, `status`, `response`, `log_tail`, duration / billed / memory. |
| `GET` | `/deployments/{deployment_id}/runs?limit=20` | Last N `TestRunSummary` rows, newest first. `limit` clamped 1-100 (service layer re-clamps at `tool_playground.py:320`). |
| `GET` | `/runs/{run_id}` | Full `TestRunDetail` (request + response payloads + log tail). 404 if missing. |
| `GET` | `/limits` | `{max_payload_bytes, invoke_timeout_seconds}` — lets the UI render caps without hardcoding. |

Audit side effect: `POST .../invoke` writes `tool.playground.invoke_<status>`
to `AuditLogger` (`tool_playground.py:124-128`) regardless of whether the
Lambda succeeded, so a timed-out or ARN-rejected invoke still leaves an audit
trail beyond the `tool_test_runs` row itself.

## Request flow

Trace of a synchronous invoke end-to-end:

```
dept admin                      deployment svc                             Lambda (a2tw-dept-tool-*)            Postgres
    |                                 |                                              |                             |
    |-- POST /invoke {payload} ------>| InvokeBody validator                         |                             |
    |                                 |   _dict_depth(payload) <= 50                 |                             |
    |                                 |   len(json.dumps(payload)) <= 240 KiB        |                             |
    |                                 | _assert_deployment_scope (dept join)         |                             |
    |                                 | ToolPlaygroundService.invoke                 |                             |
    |                                 |   SELECT deployment                          |                             |
    |                                 |   reject if status != 'succeeded'            |                             |
    |                                 |   reject if ARN !~ ^arn:aws:lambda:*:*:      |                             |
    |                                 |     function:a2tw-dept-tool-[A-Za-z0-9_-]+$  |                             |
    |                                 |   INSERT tool_test_runs (status='running') -------------------------->     |
    |                                 |   COMMIT                                     |                             |
    |                                 | asyncio.wait_for(                            |                             |
    |                                 |   run_in_executor(lambda.invoke              |                             |
    |                                 |     FunctionName=arn,                        |                             |
    |                                 |     InvocationType='RequestResponse',        |                             |
    |                                 |     LogType='Tail',                          |                             |
    |                                 |     Payload=payload_bytes),                  |                             |
    |                                 |   timeout=60s)                               |                             |
    |                                 |-------- boto3 Invoke ----------------------->|                             |
    |                                 |   (boto3 read_timeout=55s fires first,       |                             |
    |                                 |    so the socket closes before wait_for      |                             |
    |                                 |    cancels; executor thread returns)         |                             |
    |                                 |<------- {StatusCode, FunctionError?,         |                             |
    |                                 |          LogResult (b64 tail),               |                             |
    |                                 |          Payload (StreamingBody)} -----------|                             |
    |                                 | _decode_log_tail: b64 → utf-8(errors=        |                             |
    |                                 |   'replace') → strip control chars           |                             |
    |                                 |   (_CONTROL_CHAR_RE keeps \n \t \r)          |                             |
    |                                 | _parse_report_line: pull Duration /          |                             |
    |                                 |   Billed Duration / Max Memory Used from     |                             |
    |                                 |   the REPORT line; clamp by                  |                             |
    |                                 |   _MAX_REPORT_MS / _MAX_REPORT_MB            |                             |
    |                                 | body = json.loads(Payload) or {raw:...}      |                             |
    |                                 |   final_status = succeeded if !FunctionError |                             |
    |                                 |     and StatusCode < 300 else failed         |                             |
    |                                 |   UPDATE tool_test_runs SET ... ------------------------------------>     |
    |                                 |   COMMIT                                     |                             |
    |                                 | AuditLogger.log('tool.playground.invoke_'+status)                          |
    |<----- InvokeResult --------------|                                             |                             |
```

Timeout branch: on `asyncio.TimeoutError` or `botocore ReadTimeoutError`,
`_finalize_failed` (line 372) updates the row to `timed_out` and the caller
gets HTTP 400. On `ClientError`, `sanitize_aws_error` scrubs ARNs / account
IDs before the error text is surfaced.

## Extending this feature

### Add async invoke

Lambda supports `InvocationType='Event'` (fire-and-forget) and
`RequestResponse` with DynamoDB/destinations. To add an async path:

1. Add an `invocation_type` field to `InvokeBody`
   (`tool_playground.py:33`). Default stays `RequestResponse`.
2. Branch in `ToolPlaygroundService.invoke`
   (`tool_playground.py:116`): for `'Event'` skip `LogType='Tail'` (Lambda
   won't return a log tail for async) and set status straight to
   `succeeded` if `StatusCode == 202`.
3. Add a follow-up poller (`GET /runs/{id}/refresh`) that reads the
   CloudWatch Logs `/aws/lambda/<function>` log group by `RequestId` — this
   is the first place you will need real CloudWatch IAM (`logs:FilterLogEvents`
   on the tool's own log group only). The current IAM task role is
   `lambda:Invoke`-only.
4. Don't reuse the same `tool_test_runs` row for retries of an async
   completion; add an `invocation_type` column or a `parent_run_id` FK.

### Add test-case replay

Add a `tools.tool_test_cases` table keyed `(tool_id, name) UNIQUE` with a
JSONB `request_payload`. In the UI, a "Save as test case" button on the
Playground writes one; a "Replay" button calls
`POST /deployments/{deployment_id}/invoke` with the saved payload. Keep the
case store separate from `tool_test_runs` — runs are per-attempt, cases are
per-scenario. This is also the natural seam for a "smoke test on redeploy"
cron (replay every case after a new `succeeded` deployment).

### Add performance tracking

`duration_ms`, `billed_duration_ms`, and `memory_used_mb` are already
captured from the REPORT line (`_parse_report_line` at
`tool_playground.py:421`). Add a `GET /deployments/{id}/perf?window=7d`
route that aggregates `percentile_cont(0.5/0.95/0.99) WITHIN GROUP (ORDER
BY duration_ms)` from `tool_test_runs` grouped by day. Stay per-deployment
rather than per-tool — cold-start numbers shift every time the Lambda is
redeployed, so mixing deployments muddies the series. Ship it as a sparkline
on the Playground tab before promoting to a full dashboard.

## Gotchas

- **Depth cap on JSON before `json.dumps`.** `_dict_depth`
  (`tool_playground.py:59`) short-circuits above 60 and `InvokeBody`
  rejects depth > 50 BEFORE serialization. Without this, a `{"a": {"a":
  {...}}}` payload 1500 levels deep blows Python's default recursion
  limit inside `json.dumps` and takes down the uvicorn worker with a
  `RecursionError`. The cap is generous — real Lambda payloads rarely
  exceed depth 10.
- **Three-layer timeout discipline.** The Lambda itself can be configured
  up to 900 s, but the Playground enforces `INVOKE_TIMEOUT_SECONDS = 60`
  via `asyncio.wait_for`
  (`tool_playground.py:201`), AND boto3's `read_timeout = 55` s
  (`_BOTO_CONFIG` at line 80). Boto3's socket timeout must fire BEFORE
  `asyncio.wait_for` — `wait_for` cancels the coroutine but not the
  underlying executor thread, so without the boto3 cap a 15-minute Lambda
  would keep the socket open in a background thread until it finished. UX
  timeout in the frontend (`useInvokeTool` at
  `useDeptWorkstation.ts:323`) inherits whatever the HTTP client default
  is; if you raise `INVOKE_TIMEOUT_SECONDS`, raise the React-Query /
  axios timeout too or the UI will show "invoke failed" while the row
  quietly succeeds in the DB.
- **Control-char scrub on log tail.** `_CONTROL_CHAR_RE`
  (`tool_playground.py:58`) strips `\x00-\x08`, `\x0B-\x0C`, `\x0E-\x1F`,
  `\x7F` — everything that can smuggle terminal escapes, null bytes, or
  form feeds into the DB / UI. `\n`, `\t`, `\r` are intentionally kept:
  legitimate log lines need them. The UI must STILL HTML-escape on render
  (React does this by default for text content, but if anyone ever
  switches to `dangerouslySetInnerHTML` on `log_tail`, the scrub is not
  enough).
- **ARN regex on Lambda identifier.** `_DEPT_TOOL_LAMBDA_ARN_RE`
  (`tool_playground.py:52`) requires
  `^arn:aws:lambda:<region>:<12-digit>:function:a2tw-dept-tool-[A-Za-z0-9_-]+$`.
  IAM on the task role already restricts `lambda:Invoke` to
  `a2tw-dept-tool-*`, but the regex catches DB-poisoned rows (a manual
  SQL edit to `tool_lambda_deployments.lambda_function_arn` pointing at
  e.g. `arn:aws:lambda:...:function:prod-billing-worker`) before boto3
  is called, and gives a clearer error than an AWS `AccessDenied`.
  `sanitize_aws_error` additionally strips any ARNs that leak back
  through boto3 error messages — no internal-account leakage to dept
  admins.
- **Sync-only today.** `InvocationType` is hard-coded to
  `RequestResponse` (`tool_playground.py:197`). Async tools that return
  via SQS / SNS / Step Functions will appear to "succeed" at the point
  the Lambda ack'd the event, not when the real work finishes. Ship a
  dedicated async path (see "Extending this feature") instead of
  stretching `INVOKE_TIMEOUT_SECONDS`.
- **Log tail latency + 4 KiB cap.** `LogType='Tail'` returns only the
  last 4 KiB of the log stream — a verbose Lambda will have its early
  `print()` output truncated. The REPORT line is at the END of the
  stream so `_parse_report_line` still finds it, but the dept admin's
  own debug output is the first thing to get cut. For fuller logs,
  follow the CloudWatch Logs link (not currently surfaced in the UI —
  a candidate follow-up) rather than raising the tail cap. Also: a
  Lambda that exits via uncaught exception sometimes delivers the
  REPORT line on a slightly later log-ingest pass, so a single invoke
  may return `log_tail=None` and metrics `None`; the row is still
  `succeeded`/`failed` correctly from `StatusCode` + `FunctionError`.
- **Log tail is dept-admin-controlled content.** Anything the Lambda
  `print()`s lands in `log_tail` and in the DB. A dept admin who tests
  against real customer PII will persist that PII into `tool_test_runs`.
  The UI surfaces a "Playground logs may contain sensitive data" banner
  (`DeptWorkstationPage.tsx:684`). Retention policy on this table is a
  TODO (`COMMENT ON TABLE tools.tool_test_runs` at
  `020_dept_admin_workstation.sql:451`) — add a TTL before GA.
