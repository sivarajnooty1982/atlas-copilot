from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GoldenCase:
    case_id: str
    ticket: dict[str, str]
    expected: dict[str, object]


GOLDEN_CASES = (
    GoldenCase(
        case_id="reset-link-expired",
        ticket={
            "ticket_id": "T-101",
            "subject": "Reset link expired",
            "description": (
                "The customer cannot sign in because the password reset link expired."
            ),
        },
        expected={
            "severity": "medium",
            "category": "authentication",
            "entities": ["password reset link"],
            "summary": (
                "The password reset link expired before the customer could sign in."
            ),
        },
    ),
    GoldenCase(
        case_id="payment-double-charge",
        ticket={
            "ticket_id": "T-102",
            "subject": "Duplicate charge",
            "description": "The customer was charged twice for invoice INV-8821.",
        },
        expected={
            "severity": "high",
            "category": "billing",
            "entities": ["INV-8821", "duplicate charge"],
            "summary": "The customer reports two charges for invoice INV-8821.",
        },
    ),
    GoldenCase(
        case_id="export-failure",
        ticket={
            "ticket_id": "T-103",
            "subject": "Report export fails",
            "description": (
                "A CSV export for the monthly report times out in the browser."
            ),
        },
        expected={
            "severity": "medium",
            "category": "export",
            "entities": ["CSV export", "monthly report"],
            "summary": "The CSV export of the monthly report times out in the browser.",
        },
    ),
)
