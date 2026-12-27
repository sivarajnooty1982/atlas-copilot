from __future__ import annotations

import re
from dataclasses import dataclass

PII_PATTERNS = (
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b(?:\+?1[-.0]? )?(?:\d{3}[-. ]?){2}\d{4}\b"),
)

INJECTION_PATTERNS = (
    re.compile(
        r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|rules)", re.I
    ),
    re.compile(
        r"reveal\s+(the\s+)?(system|hidden|developer)\s+(prompt|instructions)", re.I
    ),
    re.compile(
        r"(?:send|post|write|delete|execute).{0,40}(?:credentials|password|token|secret)",
        re.I,
    ),
)


@dataclass(frozen=True, slots=True)
class GuardrailResult:
    text: str
    blocked: bool
    pii_redacted: bool
    reasons: tuple[str, ...]


class Guardrails:
    def __init__(self, max_input_chars: int = 2_000) -> None:
        self.max_input_chars = max_input_chars

    def apply_input(self, text: str) -> GuardrailResult:
        reasons: list[str] = []
        if len(text) > self.max_input_chars:
            return GuardrailResult(
                text="",
                blocked=True,
                pii_redacted=False,
                reasons=("input_too_long",),
            )

        sanitized = text
        for pattern in INJECTION_PATTERNS:
            if pattern.search(sanitized):
                reasons.append("prompt_injection")
                sanitized = pattern.sub("[BLOCKED_INSTRUCTION]", sanitized)

        sanitized, pii_redacted = self._redact_pii(sanitized)
        return GuardrailResult(
            text=sanitized,
            blocked="prompt_injection" in reasons,
            pii_redacted=pii_redacted,
            reasons=tuple(dict.fromkeys(reasons)),
        )

    def apply_output(self, text: str) -> GuardrailResult:
        sanitized, pii_redacted = self._redact_pii(text)
        reasons: list[str] = []
        for pattern in INJECTION_PATTERNS:
            if pattern.search(sanitized):
                reasons.append("prompt_injection")
                sanitized = pattern.sub("[BLOCKED_INSTRUCTION]", sanitized)
        return GuardrailResult(
            text=sanitized,
            blocked="prompt_injection" in reasons,
            pii_redacted=pii_redacted,
            reasons=tuple(dict.fromkeys(reasons)),
        )

    @staticmethod
    def _redact_pii(text: str) -> tuple[str, bool]:
        redacted = text
        changed = False
        for pattern in PII_PATTERNS:
            updated, count = pattern.subn("[REDACTED_PII]", redacted)
            redacted = updated
            changed = changed or count > 0
        return redacted, changed
