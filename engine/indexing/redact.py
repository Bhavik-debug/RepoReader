"""Secret redaction, applied to every file before it is stored, embedded, reranked or sent to an LLM.

Redaction is LINE-PRESERVING (never adds or removes newlines), so chunk line ranges and citations still
point at the right lines of the original file. Each secret is replaced with `[REDACTED:<kind>]`.

This is defence in depth on top of the file filter (which drops .env, key files, credential files): it
catches secrets hardcoded in ordinary source files. Pattern-based detection cannot be complete; the README
documents this limitation.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# (kind, pattern, group to redact: 0 = whole match)
_PATTERNS: list[tuple[str, re.Pattern, int]] = [
    ("private_key", re.compile(
        r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z]+ )?PRIVATE KEY-----|\Z)"), 0),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), 0),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{40,255})\b"), 0),
    ("nvidia_api_key", re.compile(r"\bnvapi-[A-Za-z0-9_\-]{20,}\b"), 0),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_\-]{20,}\b"), 0),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), 0),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"), 0),
    ("stripe_key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"), 0),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), 0),
    # scheme://user:password@host  -> keep scheme/user/host, redact the password
    ("url_credentials", re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s:/@'\"]+:([^\s@/'\"]{3,})@"), 1),
    # password = "...", api_key: '...', SECRET_TOKEN="..."  (quoted literal values only, to avoid code refs)
    ("assigned_secret", re.compile(
        r"(?i)\b[\w.\-]*(?:password|passwd|pwd|secret|api[_\-]?key|apikey|access[_\-]?token|auth[_\-]?token|"
        r"client[_\-]?secret|private[_\-]?key)[\w\-]*[\"']?\s*[:=]\s*[\"']([^\"'\s]{6,})[\"']"), 1),
]

# Values that are obviously placeholders are left alone (keeps examples/docs readable).
_PLACEHOLDER_RE = re.compile(r"(?i)^(x{4,}|\*+|<.*>|\$\{.*\}|changeme|change[-_]me|example|placeholder|your[-_].*|"
                             r"dummy|test|password|secret|none|null|todo|\.\.\.)$")


@dataclass
class RedactionResult:
    text: str
    counts: dict[str, int]

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _mask(kind: str, value: str) -> str:
    # Keep newlines inside multi-line secrets (private keys) so line numbers do not shift.
    newlines = value.count("\n")
    return f"[REDACTED:{kind}]" + ("\n" * newlines)


def redact(text: str) -> RedactionResult:
    counts: dict[str, int] = {}
    for kind, pattern, group in _PATTERNS:
        def repl(m: re.Match, kind=kind, group=group) -> str:
            value = m.group(group)
            if group and _PLACEHOLDER_RE.match(value):
                return m.group(0)
            counts[kind] = counts.get(kind, 0) + 1
            if group == 0:
                return _mask(kind, m.group(0))
            start, end = m.start(group) - m.start(0), m.end(group) - m.start(0)
            whole = m.group(0)
            return whole[:start] + _mask(kind, value) + whole[end:]
        text = pattern.sub(repl, text)
    return RedactionResult(text, counts)
