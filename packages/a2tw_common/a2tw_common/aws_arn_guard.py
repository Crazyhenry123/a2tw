"""ARN validation + error-text sanitization for user-supplied AWS input.

Shared across dept-admin services (core_domain Bedrock KB build, deployment
tool-Lambda build). Dept admins can POST arbitrary `role_arn`, `bucket_arn`,
`collection_arn`, `resource_arn`, `credentials_secret_arn`, `kendra_index_id`
values that get passed straight through to boto3. Without account-scoping a
malicious admin could point AWS at a cross-account role/bucket they control.

Exports:
  * ``validate_org_arn(arn)`` — reject any ARN outside the configured org.
  * ``extract_account_id(arn)`` — utility; returns None if no account field.
  * ``sanitize_aws_error(msg)`` — strip account IDs + ARNs from boto3 errors.

Org account IDs are read from ``A2TW_ORG_AWS_ACCOUNT_IDS`` (comma-separated).
If unset, validation is skipped with a WARNING — dev-loop bypass only. Prod
deployments MUST set this env var on every service that consumes ARNs.
"""

from __future__ import annotations

import logging
import os
import re

logger = logging.getLogger(__name__)

_ACCOUNT_ID_RE = re.compile(r"\b\d{12}\b")
_ARN_IN_ERROR_RE = re.compile(
    r"arn:aws[a-z0-9-]*:[^:\s]+:[^:\s]*:\d{12}:[^\s]*"
)


def _org_account_ids() -> set[str]:
    raw = os.getenv("A2TW_ORG_AWS_ACCOUNT_IDS", "").strip()
    if not raw:
        return set()
    return {p.strip() for p in raw.split(",") if p.strip()}


def extract_account_id(arn: str) -> str | None:
    """Return the 12-digit account ID from an ARN, or None if malformed.

    S3 bucket ARNs (``arn:aws:s3:::bucket``) legitimately have an empty
    account field — callers that accept S3 ARNs must handle None separately
    (e.g. by passing ``allow_empty_account=True`` to ``validate_org_arn``).
    """
    if not isinstance(arn, str):
        return None
    parts = arn.split(":")
    if len(parts) < 6 or parts[0] != "arn":
        return None
    account = parts[4]
    if account == "":
        return None
    if len(account) != 12 or not account.isdigit():
        return None
    return account


def validate_org_arn(
    arn: str, *, allow_empty_account: bool = False, label: str = "arn"
) -> None:
    """Raise ValueError if ``arn`` is not within the configured org account(s).

    If ``A2TW_ORG_AWS_ACCOUNT_IDS`` is unset, logs a warning and allows — this
    is the dev-loop bypass. Prod deployments MUST set the env var.

    ``allow_empty_account=True`` permits S3 bucket ARNs like
    ``arn:aws:s3:::foo`` whose account field is empty by design. Callers that
    use this flag MUST separately verify the bucket is in-account (via
    ``s3:HeadBucket`` or bucket-owner check) — this helper cannot.
    """
    if not isinstance(arn, str) or not arn.startswith("arn:"):
        raise ValueError(f"{label} is not a valid ARN")

    account = extract_account_id(arn)
    if account is None:
        if allow_empty_account:
            return
        raise ValueError(f"{label} missing account ID")

    org_accounts = _org_account_ids()
    if not org_accounts:
        logger.warning(
            "A2TW_ORG_AWS_ACCOUNT_IDS is unset; skipping ARN account-scope check for %s",
            label,
        )
        return

    if account not in org_accounts:
        raise ValueError(
            f"{label} points at account {account}, not in allowed org accounts"
        )


def sanitize_aws_error(message: str) -> str:
    """Strip account IDs and full ARNs out of a boto3 error message.

    Safe to call on arbitrary strings; returns the input unchanged when no
    sensitive patterns are found.
    """
    if not message:
        return message
    cleaned = _ARN_IN_ERROR_RE.sub("arn:aws:***:***:***:***", message)
    cleaned = _ACCOUNT_ID_RE.sub("<account>", cleaned)
    return cleaned
