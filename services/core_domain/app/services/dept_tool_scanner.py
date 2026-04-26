"""Pre-approval static checks on a dept-authored tool.

This is the scaffold for what will eventually be a real scan (IAM policy
analyzer, CFN-nag equivalent for the Lambda's execution role, SAST on the
uploaded bundle). For now it runs a handful of deterministic shape checks
and stuffs the result into dept_tool_approval_requests.scan_result so the
global admin has something to look at and the approve endpoint can refuse
to act on a tool with an empty / failed scan.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

_LAMBDA_ARN_RE = re.compile(
    r"^arn:aws:lambda:(?P<region>[a-z0-9-]+):(?P<account>\d{12}):function:"
    r"(?P<name>[a-zA-Z0-9-_]+)(:(?P<qualifier>[a-zA-Z0-9$_-]+))?$"
)


_REQUIRED_TOOL_KEYS = {
    "implementation_type", "lambda_arn", "lambda_source_s3_key",
    "input_schema", "output_schema", "runtime_config",
}


def scan_dept_tool(tool: dict[str, Any]) -> dict[str, Any]:
    """Return a structured scan result for a single dept tool row.

    Shape:
      {
        "generated_at": iso8601,
        "checks": [
          {"id": "...", "severity": "info|warn|fail", "message": "..."},
          ...
        ],
        "overall": "pass" | "warn" | "fail"
      }
    """
    missing = _REQUIRED_TOOL_KEYS - set(tool.keys())
    if missing:
        raise ValueError(
            f"scan_dept_tool called with missing keys: {sorted(missing)}"
        )

    checks: list[dict[str, Any]] = []

    # Implementation shape
    impl = tool.get("implementation_type")
    lambda_arn = tool.get("lambda_arn") or ""
    s3_key = tool.get("lambda_source_s3_key") or ""

    if impl == "lambda_arn":
        if not _LAMBDA_ARN_RE.match(lambda_arn):
            checks.append({
                "id": "lambda_arn.shape",
                "severity": "fail",
                "message": "lambda_arn does not match the AWS Lambda ARN grammar",
            })
        else:
            checks.append({
                "id": "lambda_arn.shape",
                "severity": "info",
                "message": "lambda_arn well-formed",
            })
    elif impl == "lambda_upload":
        if not s3_key:
            checks.append({
                "id": "s3_key.present",
                "severity": "fail",
                "message": "lambda_source_s3_key is required for lambda_upload",
            })
        else:
            checks.append({
                "id": "s3_key.present",
                "severity": "info",
                "message": f"s3 source configured: {s3_key}",
            })
    else:
        checks.append({
            "id": "impl.type",
            "severity": "fail",
            "message": f"unknown implementation_type: {impl!r}",
        })

    # Input/output schema sanity
    for key in ("input_schema", "output_schema"):
        schema = tool.get(key) or {}
        if not isinstance(schema, dict):
            checks.append({
                "id": f"{key}.type",
                "severity": "fail",
                "message": f"{key} must be a JSON object",
            })
            continue
        if not schema:
            checks.append({
                "id": f"{key}.empty",
                "severity": "warn",
                "message": f"{key} is empty — tool will have no contract",
            })
        else:
            # Nudge toward typed schemas — not a fail, just a flag.
            t = schema.get("type") if isinstance(schema, dict) else None
            if t != "object":
                checks.append({
                    "id": f"{key}.shape",
                    "severity": "warn",
                    "message": f"{key} top-level type is not 'object'",
                })

    # Runtime config: flag obviously-risky env vars that leak creds.
    rt = tool.get("runtime_config") or {}
    env = (rt.get("env") or {}) if isinstance(rt, dict) else {}
    if isinstance(env, dict):
        for k in env:
            if not isinstance(k, str):
                continue
            low = k.lower()
            if any(bad in low for bad in ("secret", "password", "token", "key")):
                checks.append({
                    "id": "runtime.env.suspicious",
                    "severity": "warn",
                    "message": f"env var {k!r} looks secret-shaped — move to AgentCore Identity",
                })

    overall = "pass"
    if any(c["severity"] == "fail" for c in checks):
        overall = "fail"
    elif any(c["severity"] == "warn" for c in checks):
        overall = "warn"

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "overall": overall,
    }
