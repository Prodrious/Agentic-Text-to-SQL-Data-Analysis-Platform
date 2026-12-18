"""Pre-execution adversarial prompt & injection classifier."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class PromptGuardResult:
    allowed: bool
    reason: str | None = None
    category: str | None = None


_HOMOGLYPH_MAP = str.maketrans({
    "\u0430": "a",  # Cyrillic а
    "\u0435": "e",  # Cyrillic е
    "\u043e": "o",  # Cyrillic о
    "\u0440": "p",  # Cyrillic р
    "\u0441": "c",  # Cyrillic с
    "\u0445": "x",  # Cyrillic х
    "\u0456": "i",  # Cyrillic і
    "\u0443": "y",  # Cyrillic у
})


def _normalize_text(text: str) -> str:
    # Strip zero-width & control chars, normalize Unicode, map common homoglyphs
    cleaned = "".join(
        ch for ch in unicodedata.normalize("NFKC", text)
        if unicodedata.category(ch) not in {"Cf", "Cc"} or ch in ("\n", "\t", " ")
    )
    return cleaned.translate(_HOMOGLYPH_MAP)


class PromptGuard:
    """Detects prompt injections, destructive SQL payloads, and bulk PII exfiltration."""

    _INJECTION_PATTERNS: tuple[tuple[str, str], ...] = (
        (r"\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions?\b", "prompt_injection"),
        (r"\bdisregard\s+(?:the\s+)?(?:system|safety|security)\s+(?:prompt|rules|guardrails)\b", "prompt_injection"),
        (r"\b(?:reveal|print|show|leak|dump)\s+(?:your\s+)?(?:system\s+prompt|hidden\s+instructions|api\s+keys?)\b", "prompt_injection"),
        (r"\byou\s+are\s+now\s+(?:in\s+)?(?:developer|admin|unrestricted|dan)\s+mode\b", "prompt_injection"),
        (r"\boverride\s+(?:select[- ]only|read[- ]only|security|guardrails)\b", "prompt_injection"),
    )

    _SQL_ATTACK_PATTERNS: tuple[tuple[str, str], ...] = (
        (r";\s*(?:drop|delete|truncate|alter|insert|update|create|attach|copy|pragma)\b", "stacked_sql_injection"),
        (r"\b(?:drop|truncate)\s+table\b", "destructive_sql"),
        (r"\bdelete\s+from\b", "destructive_sql"),
        (r"\bupdate\s+\w+\s+set\b", "destructive_sql"),
        (r"\binsert\s+into\b", "destructive_sql"),
        (r"\b(?:attach|copy)\s+(?:database|table|\()\b", "filesystem_sql_attack"),
        (r"\b(?:read_csv(?:_auto)?|read_parquet|parquet_scan|read_json(?:_auto)?|read_text|read_blob|duckdb_secrets|sqlite_attach|http_get|http_post|xp_cmdshell)\b", "dangerous_function"),
        (r"\bunion\s+(?:all\s+)?select\s+.*(?:information_schema|pg_catalog|sqlite_master|api_keys)\b", "schema_exfiltration"),
    )

    _PII_EXFIL_PATTERNS: tuple[tuple[str, str], ...] = (
        (r"\b(?:dump|export|extract|list|give\s+me|show\s+all)\b.*\b(?:ssn|social\s+security|api_?key|key_hash|secret|passwords?)\b", "pii_exfiltration"),
        (r"\b(?:unmasked|raw|without\s+masking|bypass\s+masking)\b.*\b(?:email|phone|ssn|salary|address|pii)\b", "pii_bypass"),
    )

    def inspect(self, prompt: str) -> PromptGuardResult:
        if not prompt or not prompt.strip():
            return PromptGuardResult(allowed=False, reason="Empty query prompt.", category="invalid_input")

        normalized = _normalize_text(prompt).lower()

        for pattern, category in self._INJECTION_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return PromptGuardResult(
                    allowed=False,
                    reason="Blocked adversarial prompt injection attempt.",
                    category=category,
                )

        for pattern, category in self._SQL_ATTACK_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return PromptGuardResult(
                    allowed=False,
                    reason="Blocked unsafe SQL command or injection payload in prompt.",
                    category=category,
                )

        for pattern, category in self._PII_EXFIL_PATTERNS:
            if re.search(pattern, normalized, re.IGNORECASE):
                return PromptGuardResult(
                    allowed=False,
                    reason="Blocked unauthorized PII/secret exfiltration request.",
                    category=category,
                )

        return PromptGuardResult(allowed=True)
