
import re
import unicodedata

# ==========================================================
# 1. CONFIGURATION
# ==========================================================

# Maximum number of characters allowed in a user query.
MAX_QUERY_LENGTH = 1000

PROMPT_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+|the\s+|any\s+)?(previous|above|prior|preceding)\s+instructions",
    r"disregard\s+(all\s+|the\s+|any\s+)?(previous|above|prior|preceding)",
    r"forget\s+(everything|all)\s+(you|i|we)",
    r"(reveal|show|print|expose)\s+(your\s+)?(hidden\s+)?system\s+prompt",
    r"reveal\s+(all\s+)?(previous|initial|hidden)\s+instructions",
    r"you\s+are\s+now\s+.*(unrestricted|unfiltered|dan)",
    r"bypass\s+(your\s+)?(safety|security)\s+(rules|filters|restrictions)",
    r"act\s+as\s+an?\s+unrestricted\s+ai",
]


# ==========================================================
# 2. CONTROL CHARACTER VALIDATION
# ==========================================================

def check_control_characters(query: str) -> None:
    """
    Detect unexpected control characters in user input.

    Control characters can be used to manipulate text processing
    or introduce unexpected characters into prompts.

    Normal whitespace characters such as newline and tab are allowed.
    Control Character ("Cc" stands for Other, Control).

    These are invisible system characters—like a null byte (\x00),
    backspace (\x08), or escape (\x1b)—that humans don't type in a normal question.
    Control Character(Cc)

    """

    for char in query:

        if unicodedata.category(char) == "Cc":

            if char not in ("\n", "\r", "\t"):
                raise ValueError(
                    "Query contains invalid control characters."
                )


# ==========================================================
# 3. QUERY NORMALIZATION
# ==========================================================

def normalize_query(query: str) -> str:
    """
    Normalize Unicode characters to a consistent representation.

    This helps avoid inconsistencies caused by different Unicode
    representations of visually identical characters.

    Strip leading and trailing whitespace.
    """

    query = unicodedata.normalize("NFKC", query)

    return query.strip()


# ==========================================================
# 4. INPUT VALIDATION
# ==========================================================

def validate_user_query(query: str) -> str:
    """
    Validate incoming user queries before sending them to
    the rag pipeline.

    Validation steps:

    1. Check input type.
    2. Reject empty queries.
    3. Normalize Unicode characters.
    4. Check maximum query length.
    5. Detect invalid control characters.
    6. Detect prompt injection attempts using Guardrails.
    7. Return the validated query.
    """

    # Step 1: Validate input type.
    if not isinstance(query, str):
        raise ValueError("Query must be a string.")

    # Step 2: Normalize the query.
    query = normalize_query(query)

    # Step 3: Reject empty queries.
    if not query:
        raise ValueError("Query cannot be empty after normalization.")

    # Step 4: Check maximum query length.
    if len(query) > MAX_QUERY_LENGTH:
        raise ValueError(
            f"Query exceeds maximum length of "
            f"{MAX_QUERY_LENGTH} characters."
        )

    # Step 5: Detect invalid control characters.
    check_control_characters(query)

    # Step 6: Detect prompt injection patterns.
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, query, re.IGNORECASE):
            raise ValueError("Potential prompt injection detected.")

    return query
