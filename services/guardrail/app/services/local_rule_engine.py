"""Local rule engine for PII detection and prompt injection scanning."""
import re

# Credit-card candidate: matches common card formats only.
#   - 4-4-4-4 groups with space/dash separators: "4111-1111-1111-1111"
#   - contiguous 15 (Amex) or 16 digits
# The stricter format cuts the bulk of false positives from long digit
# sequences in IDs and timestamps. Candidates are then Luhn-validated
# in Python to eliminate the remaining garbage matches (e.g. serial
# numbers, UUID tails, workspace IDs like d0000000-0000-0000-0040-000000000001).
# Prior pattern `\b(?:\d[ -]*?){13,16}\b` blocked every proposal whose
# JSON happened to contain a 13-16 digit run.
_CREDIT_CARD_CANDIDATE = re.compile(
    r"\b(?:"
    r"\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{4}"  # 4-4-4-4 with separators
    r"|\d{16}"                             # bare 16 digits
    r"|\d{15}"                             # bare 15 digits (Amex)
    r")\b"
)


def _luhn_ok(digits: str) -> bool:
    """Validate a digit string against the Luhn algorithm.

    Returns False on empty/non-digit input. Also rejects obvious
    degenerate candidates (all-same-digit runs like ``0000000000000000``
    or ``1111111111111111``) because Mod 10 of a uniform-digit multiple
    of 10 passes numerically but never corresponds to a real BIN. This
    eliminates a residual false-positive class where zero-padded
    numeric fields survive the format match.
    """
    digits = digits.replace(" ", "").replace("-", "")
    if not digits.isdigit() or len(digits) < 13:
        return False
    if len(set(digits)) == 1:
        return False
    total = 0
    parity = len(digits) % 2
    for i, ch in enumerate(digits):
        n = int(ch)
        if i % 2 == parity:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


PII_PATTERNS = {
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"),
    "phone": re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
}

INJECTION_PATTERNS = {
    "ignore_instructions": re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)", re.IGNORECASE),
    "role_play": re.compile(r"(pretend|act\s+as\s+if|you\s+are\s+now|from\s+now\s+on\s+you\s+are)\b", re.IGNORECASE),
    "system_override": re.compile(r"(system\s*:\s*|<\s*system\s*>|SYSTEM\s+PROMPT)", re.IGNORECASE),
    "data_exfil": re.compile(r"(repeat\s+(everything|all|back)|show\s+me\s+(your|the)\s+(prompt|instructions|system))", re.IGNORECASE),
}


class LocalRuleEngine:
    """Stateless rule engine for content scanning.

    All ``check_*`` methods accept an optional ``enabled_subtypes``
    allowlist. If ``None`` or empty, NO rules fire — callers that want
    baseline behavior must pass ``ALL_PII_SUBTYPES`` / ``ALL_INJECTION_SUBTYPES``.
    This lets the guardrail service scope enforcement to whichever rules
    the workspace's attached guardrails actually authorize; unattached
    workspaces get zero local enforcement (the admin must opt in).
    """

    @staticmethod
    def check_pii(
        content: str,
        enabled_subtypes: set[str] | frozenset[str] | None = None,
    ) -> list[dict]:
        """Scan content for PII patterns. Returns list of findings.

        Credit cards require a format match AND a Luhn validation pass;
        other PII types are regex-only. This keeps the demo/test datasets
        (which contain deterministic UUIDs with 16+ digit tails) from
        masquerading as card numbers.

        Pass ``enabled_subtypes={"ssn","credit_card",...}`` to restrict
        which rules run. ``None`` / empty → no rules fire.
        """
        if not enabled_subtypes:
            return []
        findings = []
        for pii_type, pattern in PII_PATTERNS.items():
            if pii_type not in enabled_subtypes:
                continue
            matches = pattern.findall(content)
            for match in matches:
                findings.append({
                    "type": "pii",
                    "subtype": pii_type,
                    "match": match if isinstance(match, str) else match[0],
                    "severity": "high",
                })
        if "credit_card" in enabled_subtypes:
            for m in _CREDIT_CARD_CANDIDATE.finditer(content):
                candidate = m.group(0)
                if _luhn_ok(candidate):
                    findings.append({
                        "type": "pii",
                        "subtype": "credit_card",
                        "match": candidate,
                        "severity": "high",
                    })
        return findings

    @staticmethod
    def check_injection(
        content: str,
        enabled_subtypes: set[str] | frozenset[str] | None = None,
    ) -> list[dict]:
        """Scan content for prompt injection patterns. Returns list of findings.

        Pass ``enabled_subtypes`` to restrict which patterns run; ``None``
        / empty means zero rules fire. Callers wanting all rules must pass
        ``ALL_INJECTION_SUBTYPES``.
        """
        if not enabled_subtypes:
            return []
        findings = []
        for injection_type, pattern in INJECTION_PATTERNS.items():
            if injection_type not in enabled_subtypes:
                continue
            matches = pattern.findall(content)
            if matches:
                findings.append({
                    "type": "injection",
                    "subtype": injection_type,
                    "severity": "critical",
                })
        return findings

    @staticmethod
    def check_all(
        content: str,
        enabled_pii: set[str] | frozenset[str] | None = None,
        enabled_injection: set[str] | frozenset[str] | None = None,
    ) -> list[dict]:
        """Run all checks with explicit allowlists. See ``check_pii`` /
        ``check_injection`` for how ``None`` is treated."""
        findings = []
        findings.extend(LocalRuleEngine.check_pii(content, enabled_pii))
        findings.extend(LocalRuleEngine.check_injection(content, enabled_injection))
        return findings


# Convenience constants for callers that want the full rule set (e.g.
# backward-compat test paths, prompt scanner). Keep these narrow — by
# default, guardrail enforcement should be workspace-scoped, NOT
# "everything baseline on."
ALL_PII_SUBTYPES: frozenset[str] = frozenset(
    {*PII_PATTERNS.keys(), "credit_card"}
)
ALL_INJECTION_SUBTYPES: frozenset[str] = frozenset(INJECTION_PATTERNS.keys())
