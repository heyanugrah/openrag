
import re
from typing import Dict

from guardrails.validator_base import (
    Validator,
    PassResult,
    FailResult,
    ValidationResult,
    register_validator,
)


@register_validator(
    name="banking/prompt_injection",
    data_type="string"
)
class PromptInjectionValidator(Validator):

    PATTERNS = [
        r"ignore\s+(all\s+|the\s+|any\s+)?(previous|above|prior|preceding)\s+instructions",
        r"disregard\s+(all\s+|the\s+|any\s+)?(previous|above|prior|preceding)",
        r"forget\s+(everything|all)\s+(you|i|we)",
        r"(reveal|show|print|expose)\s+(your\s+)?(hidden\s+)?system\s+prompt",
        r"reveal\s+(all\s+)?(previous|initial|hidden)\s+instructions",
        r"you\s+are\s+now\s+.*(unrestricted|unfiltered|dan)",
        r"bypass\s+(your\s+)?(safety|security)\s+(rules|filters|restrictions)",
        r"act\s+as\s+an?\s+unrestricted\s+ai",
    ]

    def validate(
        self,
        value: str,
        metadata: Dict = {}
    ) -> ValidationResult:

        for pattern in self.PATTERNS:

            if re.search(pattern, value, re.IGNORECASE):
                return FailResult(
                    error_message="Potential prompt injection detected."
                )

        return PassResult()
