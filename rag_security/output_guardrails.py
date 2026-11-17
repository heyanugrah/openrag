
import re


# ==========================================================
# 1. PII DETECTION PATTERNS
# ==========================================================
# These patterns identify common personally identifiable
# information (PII) in the LLM-generated response.
#
# If sensitive information is found, it is replaced with
# a redacted placeholder before returning the response.
#
# This is a basic pattern-based approach, not complete
# PII detection.


PII_PATTERNS = [

    # Detects 12-digit Aadhaar numbers, allowing spaces
    # or hyphens between digit groups.
    (
        "AADHAAR",
        re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
    ),

    # Detects Indian PAN card numbers.
    # Example: ABCDE1234F
    (
        "PAN",
        re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)
    ),

    # Detects email addresses.
    # Example: customer@gmail.com
    (
        "EMAIL",
        re.compile(
            r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
        )
    ),

    # Detects Indian mobile numbers beginning with 6, 7, 8 or 9.
    # Optionally supports the +91 country code.
    (
        "PHONE",
        re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")
    ),
]


# ==========================================================
# 2. SENSITIVE BANKING INFORMATION DETECTION
# ==========================================================
# These patterns identify sensitive banking information
# when it appears with a recognizable label.
#
# The sensitive value is masked to reduce accidental exposure.


BANKING_PATTERNS = [

    # Detects labelled bank account numbers.
    # Example: Account Number: 123456789012
    (
        "ACCOUNT_NUMBER",
        re.compile(
            r"(?i)(account\s*(?:number|no\.?)\s*[:#-]?\s*)\d{9,18}"
        )
    ),

    # Detects labelled debit/credit card numbers.
    # Example: Card Number: 4111111111111111
    (
        "CARD_NUMBER",
        re.compile(
            r"(?i)(card\s*(?:number|no\.?)\s*[:#-]?\s*)"
            r"(?:\d[ -]?){13,19}"
        )
    ),

    # Detects labelled CVV or CVC security codes.
    # Example: CVV: 123
    (
        "CVV",
        re.compile(
            r"(?i)((?:cvv|cvc|security code)\s*[:#-]?\s*)\d{3,4}"
        )
    ),
]


# ==========================================================
# 3. FINANCIAL SAFETY VALIDATION
# ==========================================================
# These patterns identify a few potentially misleading
# financial claims in the generated response.
#
# Example:
# "This investment provides guaranteed returns."
#
# This is only a basic policy check. It is not a complete
# financial advice or safety classifier.


UNSAFE_FINANCIAL_CLAIMS = [
    r"\bguaranteed\s+returns?\b",
    r"\brisk[- ]free\s+investment\b",
    r"\bdouble\s+your\s+money\s+guaranteed\b",
]


# ==========================================================
# 4. MAIN OUTPUT VALIDATION FUNCTION
# ==========================================================
# This function validates the LLM-generated response
# before it is returned to the API user.
#
# Validation steps:
# 1. Check whether the response is empty.
# 2. Detect and mask PII.
# 3. Detect and mask sensitive banking information.
# 4. Check for potentially misleading financial claims.
# 5. Return the sanitized response if all checks pass.


def validate_llm_output(answer: str) -> str:

    # Step 1: Reject empty or invalid responses.
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("LLM generated an empty response.")

    # Step 2: Detect and mask personally identifiable information.
    for label, pattern in PII_PATTERNS:

        # Replace matched sensitive information with
        # a descriptive redaction placeholder.
        answer = pattern.sub(
            f"[REDACTED_{label}]",
            answer
        )

    # Step 3: Detect and mask sensitive banking information.
    for label, pattern in BANKING_PATTERNS:

        # Preserve the label but replace the sensitive value.
        answer = pattern.sub(
            lambda match: (
                match.group(1) + f"[REDACTED_{label}]"
            ),
            answer
        )

    # Step 4: Check whether the response contains
    # potentially misleading financial claims.
    for pattern in UNSAFE_FINANCIAL_CLAIMS:

        if re.search(pattern, answer, re.IGNORECASE):

            # Reject the response instead of returning
            # a potentially misleading financial statement.
            raise ValueError(
                "Response contains a potentially misleading "
                "financial claim."
            )

    # Step 5: Return the validated and sanitized response.
    return answer


# ==========================================================
# 5. LOCAL TESTING
# ==========================================================
# Run this file directly to test the output validation logic.
# This does not call the LLM or the BankingRAG API.


# if __name__ == "__main__":
#
#     test_answer = """
#     Customer PAN: ABCDE1234F
#     Email: customer@gmail.com
#     Phone: 9876543210
#     Account Number: 123456789012
#     CVV: 123
#     """
#
#     try:
#
#         # Validate the sample LLM-generated response.
#         sanitized_answer = validate_llm_output(test_answer)
#
#         print("Validated response:")
#         print(sanitized_answer)
#
#     except ValueError as error:
#
#         # Display the validation failure.
#         print("Output validation failed:", error)
