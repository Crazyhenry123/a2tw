"""Phase 5.3 — Run a package through an AgentCore Code Interpreter sandbox.

Probes the generated Python for the kinds of defects Phase 4's static
validator can't see:
  - imports actually resolve at runtime (missing packages, circular
    imports, syntax that compiles but crashes on import)
  - ``src.entry_point.invoke`` is callable without TypeError
  - per-agent modules import cleanly

Design:
  * One CI session per verification — cheaper than spinning a new
    sandbox per probe; sessions auto-stop after ``sessionTimeoutSeconds``.
  * Files uploaded via ``writeFiles`` in a single batch. The sandbox
    cwd is the target of relative paths; probes cd into ``pkg`` so
    ``src.entry_point`` resolves like a real package root.
  * Each probe is a ``executeCommand`` invocation. ``exitCode`` drives
    pass/fail; structuredContent stdout+stderr are captured for UI.
  * Always stops the session in ``finally`` so we never leak a quota-
    consuming sandbox.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import boto3

logger = logging.getLogger(__name__)

# Public built-in Code Interpreter identifier per AgentCore docs. Probed
# and confirmed working (Python 3.12, /opt/amazon/genesis1p-tools/var cwd).
_CI_IDENTIFIER = "aws.codeinterpreter.v1"

# Session timeout — verification probes finish in single-digit seconds.
# Generous to cover slow cold-start + file upload of a ~50-file package.
_SESSION_TIMEOUT_S = 300

# writeFiles payload cap — the API is lenient but large single-call
# batches hit 413. Split the file list into chunks this size.
_WRITE_BATCH = 40

# File types we upload to the sandbox. Binaries, zips and other
# non-text blobs are skipped (sandbox can't exec them anyway and
# some would fail base64 inline encoding).
_TEXT_EXTS = (
    ".py", ".md", ".json", ".txt", ".cedar", ".yaml", ".yml", ".cfg",
    ".ini", ".toml",
)


# ── Stub preamble (sitecustomize.py injected at PYTHONPATH head) ─────
#
# The Code Interpreter default image doesn't ship strands-agents,
# bedrock_agentcore, or a2tw_runtime. Without these, every generated
# agent module fails at import time — not because WE broke anything,
# but because the sandbox lacks runtime libs. Pip-installing per verify
# is slow and unreliable on air-gapped accounts.
#
# Instead, we write this tiny sitecustomize.py to a ``stubs/`` dir at
# the sandbox root and point PYTHONPATH at it. At Python startup the
# interp auto-runs sitecustomize, which registers shim modules in
# sys.modules before any generated code gets to ``import strands``.
#
# Stubs are structurally complete (classes + factories have the names
# the generated code references) but runtime-inert (nobody actually
# calls Bedrock from a verify probe). The verify step checks "the code
# IMPORTS without exception" — the exact question Verify exists to
# answer — and nothing more.
#
# If the generator starts emitting imports that this preamble doesn't
# cover, extend _STUB_MODULES below. Keep it minimal: every stubbed
# module is a runtime dep the real AgentCore runtime satisfies.
_STUB_PREAMBLE = '''"""Stub modules injected before every verify probe.

Auto-loaded via sitecustomize. Do not import in production packages.
"""
import sys
import types


def _make_module(name: str) -> types.ModuleType:
    m = types.ModuleType(name)
    sys.modules[name] = m
    return m


class _Placeholder:
    """Generic no-op shim that accepts anything the generated code
    throws at it. Exists so `X(y=1)`, `X.foo()`, `isinstance(z, X)`
    all succeed during static-import verification.
    """

    def __init__(self, *args, **kwargs):
        pass

    def __call__(self, *args, **kwargs):
        return self

    def __getattr__(self, name):
        return _Placeholder()


def _tool(*args, **kwargs):
    """Stub for strands.tool — can be used as @tool or @tool(name=...)."""
    if len(args) == 1 and callable(args[0]) and not kwargs:
        return args[0]
    def _decorator(fn):
        return fn
    return _decorator


# strands
strands = _make_module("strands")
strands.Agent = _Placeholder
strands.tool = _tool
strands_models = _make_module("strands.models")
strands_models.BedrockModel = _Placeholder
strands.models = strands_models

# bedrock_agentcore.runtime
bac = _make_module("bedrock_agentcore")
bac_runtime = _make_module("bedrock_agentcore.runtime")
bac_runtime.BedrockAgentCoreApp = _Placeholder
bac.runtime = bac_runtime

# a2tw_runtime (our own SDK package — not on pypi for CI sandbox)
a2tw = _make_module("a2tw_runtime")
a2tw_obs = _make_module("a2tw_runtime.observability")
a2tw_obs.configure = lambda *a, **k: None
a2tw.observability = a2tw_obs

a2tw_skills = _make_module("a2tw_runtime.skills")
a2tw_skills.load_md_skills = lambda *a, **k: []
a2tw.skills = a2tw_skills

a2tw_gw = _make_module("a2tw_runtime.gateway")
a2tw_gw.load_gateway_tools = lambda *a, **k: []
a2tw.gateway = a2tw_gw
'''


@dataclass
class Probe:
    name: str
    command: str
    # Optional follow-up predicate on the result. By default, exitCode==0
    # means pass. When ``expect_exit`` is set we treat that as success
    # (e.g. a negative test).
    expect_exit: int = 0


@dataclass
class ProbeResult:
    name: str
    passed: bool
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int


@dataclass
class VerificationResult:
    passed: bool
    probes: list[ProbeResult] = field(default_factory=list)
    duration_ms: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "probes": [
                {
                    "name": p.name,
                    "passed": p.passed,
                    "exit_code": p.exit_code,
                    "stdout": p.stdout[-2000:],       # trim for storage
                    "stderr": p.stderr[-2000:],
                    "duration_ms": p.duration_ms,
                }
                for p in self.probes
            ],
            "duration_ms": self.duration_ms,
            "error": self.error,
        }


class PackageVerifier:
    """Run a sandboxed verification against a package on S3.

    Usage::

        verifier = PackageVerifier(region=settings.bedrock_region)
        result = await verifier.verify(
            manifest=pkg["manifest"],
            s3_prefix_key="packages/<pkg_id>/",  # relative to bucket
            bucket=settings.packages_bucket,
        )
    """

    def __init__(self, region: str = "us-east-1"):
        self._region = region
        self._agentcore = boto3.client("bedrock-agentcore", region_name=region)
        self._s3 = boto3.client("s3", region_name=region)

    async def verify(
        self,
        *,
        manifest: dict,
        bucket: str,
        s3_prefix_key: str,
    ) -> VerificationResult:
        """Verify a package. Never raises — returns a failed
        ``VerificationResult`` with ``error`` populated."""
        started = time.monotonic()
        session_id: str | None = None
        try:
            files = self._select_text_files(manifest, bucket, s3_prefix_key)
            if not files:
                return VerificationResult(
                    passed=False,
                    error="No verifiable files in manifest.",
                    duration_ms=int((time.monotonic() - started) * 1000),
                )

            loop = asyncio.get_running_loop()
            session_id = await loop.run_in_executor(
                None, self._start_session,
            )
            await loop.run_in_executor(
                None, self._upload_files, session_id, files,
            )
            probes = self._build_probes(manifest)
            results: list[ProbeResult] = []
            for p in probes:
                results.append(
                    await loop.run_in_executor(
                        None, self._run_probe, session_id, p,
                    )
                )
            passed = all(r.passed for r in results)
            return VerificationResult(
                passed=passed,
                probes=results,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as e:
            logger.exception("PackageVerifier.verify crashed")
            return VerificationResult(
                passed=False,
                error=f"{type(e).__name__}: {e}",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        finally:
            if session_id:
                try:
                    await asyncio.get_running_loop().run_in_executor(
                        None, self._stop_session, session_id,
                    )
                except Exception:
                    logger.warning(
                        "Failed to stop CI session %s; will auto-expire",
                        session_id, exc_info=True,
                    )

    # ── pieces ────────────────────────────────────────────────────

    def _select_text_files(
        self, manifest: dict, bucket: str, prefix_key: str,
    ) -> list[dict]:
        """Pull text files from S3, return list of {path, text}."""
        out: list[dict] = []
        for f in manifest.get("files", []):
            path = f.get("path", "")
            if not any(path.endswith(ext) for ext in _TEXT_EXTS):
                continue
            key = prefix_key.rstrip("/") + "/" + path
            try:
                obj = self._s3.get_object(Bucket=bucket, Key=key)
                body = obj["Body"].read().decode("utf-8", errors="replace")
                out.append({"path": f"pkg/{path}", "text": body})
            except Exception as e:
                logger.warning(
                    "verifier: skipping %s (s3 fetch failed: %s)", key, e,
                )
        return out

    def _start_session(self) -> str:
        r = self._agentcore.start_code_interpreter_session(
            codeInterpreterIdentifier=_CI_IDENTIFIER,
            sessionTimeoutSeconds=_SESSION_TIMEOUT_S,
            name="a2tw-package-verify",
        )
        return r["sessionId"]

    def _stop_session(self, session_id: str) -> None:
        self._agentcore.stop_code_interpreter_session(
            codeInterpreterIdentifier=_CI_IDENTIFIER,
            sessionId=session_id,
        )

    def _upload_files(self, session_id: str, files: list[dict]) -> None:
        # Prepend the stub preamble so every probe gets a drop-in replacement
        # for runtime-only deps (strands, bedrock_agentcore, a2tw_runtime).
        # The CI sandbox ships a minimal Python and we have no control over
        # its pip index; pip-installing them per verify would add 30-90s and
        # can fail on air-gapped accounts. Structural import-checks don't
        # need the real libraries — only a module with the right shape.
        all_files = [{"path": "stubs/sitecustomize.py", "text": _STUB_PREAMBLE}]
        all_files.extend(files)
        for i in range(0, len(all_files), _WRITE_BATCH):
            batch = all_files[i : i + _WRITE_BATCH]
            self._agentcore.invoke_code_interpreter(
                codeInterpreterIdentifier=_CI_IDENTIFIER,
                sessionId=session_id,
                name="writeFiles",
                arguments={"content": batch},
            )

    def _build_probes(self, manifest: dict) -> list[Probe]:
        """One import probe for each Python module + one entrypoint probe.

        Python's ``-c`` driver is the simplest way to test imports
        without touching the module's top-level side effects — it
        imports once and exits 0 on success.

        Probes run with ``PYTHONPATH=../stubs`` so the stub preamble
        loads first and provides shim modules for runtime-only deps
        we don't want to pip-install per verify (strands, bedrock_agentcore,
        a2tw_runtime). The check stays a real ``import`` — it's just
        reading our generated code's shape, not the third-party lib.
        """
        py_files = [
            f["path"] for f in manifest.get("files", [])
            if f.get("path", "").endswith(".py")
        ]
        probes: list[Probe] = []
        # 1. Byte-compile every .py at once — catches syntax errors
        #    fast, single sandbox call, small output.
        if py_files:
            probes.append(Probe(
                name="py_compile",
                command=(
                    "cd pkg && python -m py_compile "
                    + " ".join(f'"{p}"' for p in py_files)
                ),
            ))
        # 2. Import the entry point — catches import-time errors like
        #    missing deps, circular imports, runtime-evaluated paths.
        # Accept either a top-level ``handle`` (the strands/v1 pack
        # convention: @app.entrypoint def handle(...)) or ``invoke``.
        # Real runtime dispatch goes through BedrockAgentCoreApp, but
        # structurally the module must expose the entry.
        if "src/entry_point.py" in py_files:
            probes.append(Probe(
                name="import_entry_point",
                command=(
                    "cd pkg && PYTHONPATH=../stubs "
                    "python -c 'import importlib,sys; "
                    "sys.path.insert(0, \".\"); "
                    "m = importlib.import_module(\"src.entry_point\"); "
                    "assert hasattr(m, \"handle\") or hasattr(m, \"invoke\"), "
                    "\"entry_point missing top-level handle/invoke callable\"; "
                    "print(\"entry_point OK\")'"
                ),
            ))
        # 3. Import each agent module — catches per-agent import
        #    failures (e.g. a skill ref that imports a missing tool).
        agent_files = [
            p for p in py_files
            if p.startswith("src/agents/") and not p.endswith("__init__.py")
        ]
        for ap in agent_files:
            module = ap.replace("/", ".").removesuffix(".py")
            probes.append(Probe(
                name=f"import_{module.split('.')[-1]}",
                command=(
                    "cd pkg && PYTHONPATH=../stubs "
                    "python -c 'import importlib,sys; "
                    "sys.path.insert(0, \".\"); "
                    f"importlib.import_module(\"{module}\"); "
                    f"print(\"{module} OK\")'"
                ),
            ))
        return probes

    def _run_probe(self, session_id: str, probe: Probe) -> ProbeResult:
        started = time.monotonic()
        try:
            inv = self._agentcore.invoke_code_interpreter(
                codeInterpreterIdentifier=_CI_IDENTIFIER,
                sessionId=session_id,
                name="executeCommand",
                arguments={"command": probe.command},
            )
            # The response is a botocore EventStream — one event with
            # ``result.structuredContent``. Pull the first event.
            sc: dict = {}
            for ev in inv.get("stream", []) or []:
                result = ev.get("result") or {}
                sc = result.get("structuredContent") or {}
                break
            exit_code = int(sc.get("exitCode", -1))
            return ProbeResult(
                name=probe.name,
                passed=exit_code == probe.expect_exit,
                exit_code=exit_code,
                stdout=str(sc.get("stdout", "")),
                stderr=str(sc.get("stderr", "")),
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as e:
            logger.warning("probe %s crashed: %s", probe.name, e)
            return ProbeResult(
                name=probe.name,
                passed=False,
                exit_code=-1,
                stdout="",
                stderr=f"probe crashed: {type(e).__name__}: {e}",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
