import re
from typing import Iterable


ENTITY_THRESHOLDS = {
    "PERSON": 0.75,
    "EMAIL_ADDRESS": 0.80,
    "PHONE_NUMBER": 0.80,
    "CREDIT_CARD": 0.90,
    "IBAN_CODE": 0.90,
    "US_SSN": 0.90,
    "US_DRIVER_LICENSE": 0.90,
    "US_PASSPORT": 0.90,
    "AADHAAR": 0.90,
    "PAN": 0.90,
    "GSTIN": 0.90,
    "ACCOUNT_NUMBER": 0.90,
    "EMPLOYEE_ID": 0.85,
    "IDENTIFIER": 0.85,
    "CVV": 0.90,
}

DEFAULT_THRESHOLD = 0.70
RELATIONSHIP_THRESHOLD = 0.85

_PII_TOKEN_PATTERN = re.compile(
    r"\[PII_(PERSON|EMAIL_ADDRESS|PHONE_NUMBER|CREDIT_CARD|IBAN_CODE|US_SSN|"
    r"US_DRIVER_LICENSE|US_PASSPORT|AADHAAR|PAN|GSTIN|ACCOUNT_NUMBER|"
    r"EMPLOYEE_ID|IDENTIFIER|CVV)_[A-F0-9]{32}_\d+\]"
)

_RELATIONSHIP_PATTERN = re.compile(
    r"\b(reports to|manager|manages|works for|supervisor|subordinate|"
    r"owned by|owner|relationship|related to|belongs to|approved by|"
    r"under|works with)\b",
    re.IGNORECASE,
)


def entity_types_in_texts(texts: Iterable[str]) -> set[str]:
    entity_types: set[str] = set()
    for text in texts:
        if not isinstance(text, str):
            continue
        entity_types.update(match.group(1) for match in _PII_TOKEN_PATTERN.finditer(text))
    return entity_types


def pii_quality_threshold(*texts: str) -> float:
    entity_types = entity_types_in_texts(texts)
    threshold = max(
        (ENTITY_THRESHOLDS.get(entity_type, DEFAULT_THRESHOLD)
         for entity_type in entity_types),
        default=DEFAULT_THRESHOLD,
    )
    if any(_RELATIONSHIP_PATTERN.search(text) for text in texts if isinstance(text, str)):
        threshold = max(threshold, RELATIONSHIP_THRESHOLD)
    return threshold
