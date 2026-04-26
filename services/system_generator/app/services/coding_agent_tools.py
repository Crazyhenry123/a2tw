"""Strands tools for the dept-admin Tool Coding Agent.

Workspace model: each coding session owns an S3 prefix
``s3://{workspace_s3_bucket}/{workspace_s3_prefix}/`` that holds the current
draft source tree. All four tools operate against that workspace.

Strands calls tool functions synchronously, so each call builds its own boto3
S3 client (fast; no connection-pooling complexity). All state is in S3 — we
never cache files in-process so concurrent sessions stay isolated.

Tools exposed to Claude:
  * list_files           — list files in the workspace with sizes
  * read_file            — read a file's contents
  * write_file           — create or overwrite a file (preserves dir structure)
  * delete_file          — remove a file from the workspace
  * run_static_check     — syntax-check Python/JS, no network, no execution
"""

from __future__ import annotations

import ast
import logging
import os
import re

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from strands import tool

logger = logging.getLogger(__name__)

_BOTO_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "adaptive"},
    connect_timeout=5,
    read_timeout=15,
)

# ── Per-turn context ───────────────────────────────────────────────────────
# Set by engine before each agent turn; tools read these to scope S3 ops.
_workspace_bucket: str = ""
_workspace_prefix: str = ""
_region: str = "us-east-1"

# Caps prevent a confused agent from DoSing S3 or filling DB with huge files.
MAX_FILE_BYTES = 512 * 1024        # 512 KB per file — Lambda code, not binaries
MAX_WORKSPACE_FILES = 200          # hard cap on files per session
MAX_PATH_LEN = 256
# Allowed file extensions for tool code. Matches the runtimes we support in
# tool_code_artifacts.runtime (python3.11/12/13, nodejs20/22).
_ALLOWED_SUFFIXES = {".py", ".js", ".mjs", ".ts", ".json", ".txt", ".md", ".yaml", ".yml", ".toml"}
_PATH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")


def set_workspace_context(*, bucket: str, prefix: str, region: str = "us-east-1") -> None:
    """Engine calls this before running a turn."""
    global _workspace_bucket, _workspace_prefix, _region
    _workspace_bucket = bucket
    _workspace_prefix = prefix.rstrip("/") + "/"
    _region = region


def _s3():
    return boto3.client("s3", region_name=_region, config=_BOTO_CONFIG)


def validate_workspace_path(path: str) -> str:
    """Normalize and validate a workspace-relative path.

    Raises ValueError for escaping paths (``..``), absolute paths, wrong
    extensions, or characters outside the safe set. Returns the normalized
    relative path (no leading slash).
    """
    if not isinstance(path, str) or not path:
        raise ValueError("path must be a non-empty string")
    if len(path) > MAX_PATH_LEN:
        raise ValueError(f"path exceeds max length {MAX_PATH_LEN}")
    if path.startswith("/"):
        raise ValueError("absolute paths are not allowed; use relative paths")
    if ".." in path.split("/"):
        raise ValueError("parent-directory traversal (..) is not allowed")
    if not _PATH_RE.match(path):
        raise ValueError(
            "path contains disallowed characters; use [A-Za-z0-9_./-] only"
        )
    # Normalize ./a -> a, collapse // -> /
    normalized = os.path.normpath(path).replace("\\", "/")
    if normalized.startswith(".."):
        raise ValueError("path escapes workspace")
    # Reject dotfiles (.env, .gitignore, etc.) — they bypass our extension
    # allowlist and often hold secrets or shell-level config we don't want
    # shipped to Lambda.
    basename = os.path.basename(normalized)
    if basename.startswith("."):
        raise ValueError(f"dotfile {basename!r} is not allowed")
    suffix = os.path.splitext(normalized)[1].lower()
    if not suffix or suffix not in _ALLOWED_SUFFIXES:
        raise ValueError(
            f"file extension {suffix!r} not allowed; "
            f"permitted: {sorted(_ALLOWED_SUFFIXES)}"
        )
    return normalized


def workspace_s3_key(relpath: str) -> str:
    return f"{_workspace_prefix}{relpath}"


# Back-compat aliases (kept so existing call sites in coding_agent_engine
# don't break mid-refactor; prefer the public names above).
_validate_path = validate_workspace_path
_s3_key = workspace_s3_key


# ── Tools exposed to the agent ────────────────────────────────────────────


@tool
def list_files() -> str:
    """List every file in the current tool workspace with its size in bytes.

    Returns a newline-separated listing: ``<relpath>\t<size_bytes>``. Use this
    before read_file / write_file to see what exists.
    """
    if not _workspace_bucket:
        return "ERROR: workspace not initialized"
    s3 = _s3()
    try:
        paginator = s3.get_paginator("list_objects_v2")
        lines: list[str] = []
        for page in paginator.paginate(Bucket=_workspace_bucket, Prefix=_workspace_prefix):
            for obj in page.get("Contents", []):
                key: str = obj["Key"]
                relpath = key[len(_workspace_prefix):] if key.startswith(_workspace_prefix) else key
                if not relpath:
                    continue
                lines.append(f"{relpath}\t{obj['Size']}")
        if not lines:
            return "(empty workspace)"
        return "\n".join(lines)
    except ClientError as e:
        logger.warning("list_files failed: %s", e)
        return f"ERROR: {e.response.get('Error', {}).get('Code', 'ClientError')}"


@tool
def read_file(path: str) -> str:
    """Read a file from the workspace and return its contents as UTF-8 text.

    Args:
      path: workspace-relative path (e.g. ``handler.py`` or ``src/lib/util.py``).
    """
    if not _workspace_bucket:
        return "ERROR: workspace not initialized"
    try:
        rel = _validate_path(path)
    except ValueError as e:
        return f"ERROR: {e}"
    s3 = _s3()
    try:
        resp = s3.get_object(Bucket=_workspace_bucket, Key=_s3_key(rel))
        body: bytes = resp["Body"].read()
        if len(body) > MAX_FILE_BYTES:
            return f"ERROR: file exceeds {MAX_FILE_BYTES} bytes"
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            return "ERROR: file is not valid UTF-8"
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "ClientError")
        if code in ("NoSuchKey", "404"):
            return f"ERROR: file not found: {rel}"
        logger.warning("read_file failed: %s", e)
        return f"ERROR: {code}"


@tool
def write_file(path: str, content: str) -> str:
    """Create or overwrite a file in the workspace.

    Args:
      path: workspace-relative path.
      content: UTF-8 text content. Max 512 KB.

    Returns a one-line status, e.g. ``wrote 1234 bytes to handler.py``.
    """
    if not _workspace_bucket:
        return "ERROR: workspace not initialized"
    try:
        rel = _validate_path(path)
    except ValueError as e:
        return f"ERROR: {e}"

    if not isinstance(content, str):
        return "ERROR: content must be a string"
    data = content.encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        return f"ERROR: content exceeds {MAX_FILE_BYTES} bytes"

    s3 = _s3()
    # Enforce the workspace file-count cap before writing a new key.
    try:
        existing = s3.list_objects_v2(
            Bucket=_workspace_bucket, Prefix=_workspace_prefix, MaxKeys=MAX_WORKSPACE_FILES + 1
        )
        count = existing.get("KeyCount", 0)
        if count >= MAX_WORKSPACE_FILES:
            # If this key already exists, it's an overwrite and allowed.
            keys = {o["Key"] for o in existing.get("Contents", [])}
            if _s3_key(rel) not in keys:
                return f"ERROR: workspace file cap ({MAX_WORKSPACE_FILES}) reached"
    except ClientError:
        pass  # non-fatal; best-effort cap

    try:
        s3.put_object(
            Bucket=_workspace_bucket,
            Key=_s3_key(rel),
            Body=data,
            ContentType="text/plain; charset=utf-8",
        )
    except ClientError as e:
        logger.warning("write_file failed: %s", e)
        return f"ERROR: {e.response.get('Error', {}).get('Code', 'ClientError')}"
    return f"wrote {len(data)} bytes to {rel}"


@tool
def delete_file(path: str) -> str:
    """Delete a file from the workspace. No-op if the file doesn't exist."""
    if not _workspace_bucket:
        return "ERROR: workspace not initialized"
    try:
        rel = _validate_path(path)
    except ValueError as e:
        return f"ERROR: {e}"
    s3 = _s3()
    try:
        s3.delete_object(Bucket=_workspace_bucket, Key=_s3_key(rel))
    except ClientError as e:
        logger.warning("delete_file failed: %s", e)
        return f"ERROR: {e.response.get('Error', {}).get('Code', 'ClientError')}"
    return f"deleted {rel}"


@tool
def run_static_check(path: str) -> str:
    """Run a sandboxed static check on a Python or JS file.

    * ``.py`` → parse with ``ast.parse`` (syntax only; does NOT import modules
      or run code, so this is safe against arbitrary agent-generated input).
    * ``.js`` / ``.mjs`` / ``.ts`` → no-op (static JS parse needs node; defer
      to CodeBuild's ``npm install`` + ``node --check`` in Phase 4).

    Returns ``ok`` or ``ERROR: <msg>``.
    """
    if not _workspace_bucket:
        return "ERROR: workspace not initialized"
    try:
        rel = _validate_path(path)
    except ValueError as e:
        return f"ERROR: {e}"
    suffix = os.path.splitext(rel)[1].lower()

    s3 = _s3()
    try:
        resp = s3.get_object(Bucket=_workspace_bucket, Key=_s3_key(rel))
        body = resp["Body"].read()
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "ClientError")
        return f"ERROR: cannot read {rel}: {code}"

    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return "ERROR: file is not valid UTF-8"

    if suffix == ".py":
        try:
            ast.parse(text)
        except SyntaxError as e:
            return f"ERROR: SyntaxError at line {e.lineno}: {e.msg}"
        return "ok"
    if suffix in {".js", ".mjs", ".ts"}:
        return "ok (static check for JS/TS deferred to CodeBuild)"
    return f"ok (no static checker for {suffix})"


CODING_AGENT_TOOLS = [list_files, read_file, write_file, delete_file, run_static_check]
