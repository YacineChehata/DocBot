"""Filtrage des données sensibles AVANT tout envoi au LLM.

Consigne du projet : « jamais de données personnelles brutes envoyées telles quelles au LLM ».
Le code importé peut contenir des clés API, mots de passe, e-mails, adresses IP...
Ce module les remplace par des marqueurs neutres ([REDACTED_...]).
Le contenu filtré est aussi le seul stocké en base.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# L'ordre compte : les motifs les plus spécifiques d'abord.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("OPENAI_KEY", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b")),
    ("GOOGLE_KEY", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("AWS_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GROQ_KEY", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("BEARER", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{16,}=*")),
    ("DB_URL_PASSWORD", re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s:/@'\"]+:)([^\s@'\"]+)(@)")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("IP", re.compile(r"\b(?!127\.0\.0\.1\b)(?!0\.0\.0\.0\b)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")),
    ("PHONE", re.compile(r"(?<![\w.])(?:\+\d{1,3}(?:[ .-]?\d{2,4}){2,5}|0\d(?:[ .-]?\d{2}){4})(?![\w.])")),
]

# Affectations du type password = "xxx", API_KEY: 'xxx', "secret": "xxx"
_ASSIGNMENT = re.compile(
    r"""(?ix)
    (?P<key>["']?[\w.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|client[_-]?secret|auth)[\w.-]*["']?)
    (?P<sep>\s*(?:=|:|=>)\s*)
    (?P<quote>["'])(?P<value>[^"'\n]{4,})(?P=quote)
    """
)

# Valeurs qui ne sont pas des secrets (variables d'env, placeholders...)
_SAFE_VALUE = re.compile(r"(?i)^(?:\$\{?\w+\}?|<[^>]+>|\*+|x+|changeme|your[_-].*|example.*|dummy|test|none|null|redacted.*|process\.env.*|os\.getenv.*)$")

SENSITIVE_FILENAMES = re.compile(
    r"(?i)(^|/)(\.env(\..*)?|.*\.pem|.*\.key|.*\.p12|.*\.pfx|id_rsa.*|id_ed25519.*|credentials.*|secrets?\.(json|ya?ml|toml)|\.npmrc|\.pypirc)$"
)


@dataclass
class SanitizeResult:
    text: str
    counts: Counter = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def is_sensitive_file(path: str) -> bool:
    """Fichiers jamais importés (.env, clés privées...)."""
    return bool(SENSITIVE_FILENAMES.search(path.replace("\\", "/")))


def sanitize(text: str) -> SanitizeResult:
    counts: Counter = Counter()

    def _assign(m: re.Match[str]) -> str:
        value = m.group("value")
        if _SAFE_VALUE.match(value.strip()) or value.startswith("[REDACTED"):
            return m.group(0)
        counts["SECRET"] += 1
        return f"{m.group('key')}{m.group('sep')}{m.group('quote')}[REDACTED_SECRET]{m.group('quote')}"

    text = _ASSIGNMENT.sub(_assign, text)

    for label, pattern in _PATTERNS:
        if label == "DB_URL_PASSWORD":
            def _db(m: re.Match[str]) -> str:
                counts[label] += 1
                return f"{m.group(1)}[REDACTED_PASSWORD]{m.group(3)}"
            text = pattern.sub(_db, text)
            continue

        def _repl(m: re.Match[str], label: str = label) -> str:
            counts[label] += 1
            return f"[REDACTED_{label}]"

        text = pattern.sub(_repl, text)

    return SanitizeResult(text=text, counts=counts)
