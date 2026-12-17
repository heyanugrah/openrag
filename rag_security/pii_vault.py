import hashlib
import os
import re
import uuid
from functools import lru_cache
from typing import Any

import redis.asyncio as redis
from cryptography.fernet import Fernet, MultiFernet
from fastapi.concurrency import run_in_threadpool
from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
from presidio_analyzer.nlp_engine import NlpEngineProvider

# Role required inside the Keycloak JWT (realm_access.roles) to view restored PII.
PII_ACCESS_ROLE = os.getenv("PII_ACCESS_ROLE", "openrag-pii-access")

# How long encrypted original values live inside Redis (default: 5 minutes).
PII_VAULT_TTL_SECONDS = int(os.getenv("PII_VAULT_TTL_SECONDS", "300"))

# Matches vault placeholders such as "[PII_PERSON_A1B2C3_1]".
_TOKEN_PATTERN = re.compile(r"\[PII_[A-Z0-9_]+\]")

# Allowlist of entity types that will be masked. Everything else is ignored.
_PII_ENTITIES = {
    "PERSON",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "CREDIT_CARD",
    "IBAN_CODE",
    "US_SSN",
    "US_DRIVER_LICENSE",
    "US_PASSPORT",
    "AADHAAR",
    "PAN",
    "ACCOUNT_NUMBER",
    "EMPLOYEE_ID",
    "IDENTIFIER",
    "CVV",
    "GSTIN",
}


class PIIVaultError(RuntimeError):
    """
    Fail-closed exception raised whenever PII cannot be safely detected,
    encrypted, stored, or retrieved. Stopping the request prevents raw PII
    from accidentally leaking to an LLM or logs.
    """


# ---------------------------------------------------------------------------
# 1. ANALYZER INITIALIZATION & WARM-UP
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _analyzer() -> AnalyzerEngine:
    """
    Builds and caches (singleton) the Presidio AnalyzerEngine backed by spaCy
    ('en_core_web_sm') plus custom regex recognizers for Indian IDs and
    labelled banking/enterprise fields.

    Cached with lru_cache(maxsize=1) so the spaCy model is loaded only once
    per worker process instead of on every request.
    """
    nlp_engine = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
        }
    ).create_engine()

    analyzer = AnalyzerEngine(
        nlp_engine=nlp_engine,
        supported_languages=["en"],
    )

    # Custom recognizer: 12-digit Aadhaar-style format (with optional spaces/dashes)
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="AADHAAR",
            patterns=[
                Pattern(
                    name="aadhaar",
                    regex=r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
                    score=0.85,
                )
            ],
        )
    )

    # Custom recognizer: Indian PAN card format (e.g. "ABCDE1234F")
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="PAN",
            patterns=[
                Pattern(
                    name="pan",
                    regex=r"\b[A-Z]{5}\d{4}[A-Z]\b",
                    score=0.9,
                )
            ],
        )
    )

    # Custom recognizer: 15-character Indian GSTIN format
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="GSTIN",
            patterns=[
                Pattern(
                    name="gstin",
                    regex=r"(?i)\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]\b",
                    score=0.95,
                )
            ],
        )
    )

    # Custom recognizer: 10-digit Indian mobile numbers starting with 6-9
    # Example: "+91 9876543210" or "9876543210"
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="PHONE_NUMBER",
            patterns=[
                Pattern(
                    name="indian_mobile_number",
                    regex=r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)",
                    score=0.85,
                )
            ],
        )
    )

    # Custom recognizer: 6 to 18 digit account numbers following common labels
    # Example: "account number is 1234567890" -> matches "1234567890"
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="ACCOUNT_NUMBER",
            patterns=[
                Pattern(
                    name="account_number_is",
                    regex=r"(?i)(?<=account number is )\d{6,18}\b",
                    score=0.9,
                ),
                Pattern(
                    name="account_number_labelled",
                    regex=r"(?i)(?<=account number: )\d{6,18}\b",
                    score=0.9,
                ),
                Pattern(
                    name="account_no_labelled",
                    regex=r"(?i)(?<=account no: )\d{6,18}\b",
                    score=0.9,
                ),
            ],
        )
    )

    # Custom recognizer: Employee IDs following common labels
    # Example: "employee id: EMP-4021" -> matches "EMP-4021"
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="EMPLOYEE_ID",
            patterns=[
                Pattern(
                    name="employee_id_is",
                    regex=r"(?i)(?<=employee id is )[\w-]{1,32}\b",
                    score=0.9,
                ),
                Pattern(
                    name="employee_id_labelled",
                    regex=r"(?i)(?<=employee id: )[\w-]{1,32}\b",
                    score=0.9,
                ),
                Pattern(
                    name="employee_id_unpunctuated",
                    regex=r"(?i)(?<=employee id )(?!is\b)[\w-]{1,32}\b",
                    score=0.9,
                ),
            ],
        )
    )

    # Custom recognizer: Generic customer/policy/member/JSON IDs
    # Example: '"employee_id": EMP-101' -> matches "EMP-101"
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="IDENTIFIER",
            patterns=[
                Pattern(
                    name="labelled_customer_or_policy_id",
                    regex=r"(?i)(?<=customer id: )[\w-]{1,32}\b",
                    score=0.9,
                ),
                Pattern(
                    name="labelled_policy_id",
                    regex=r"(?i)(?<=policy id: )[\w-]{1,32}\b",
                    score=0.9,
                ),
                Pattern(
                    name="labelled_member_id",
                    regex=r"(?i)(?<=member id: )[\w-]{1,32}\b",
                    score=0.9,
                ),
                Pattern(
                    name="json_id_field",
                    regex=r'(?i)(?<="id": )[\w-]{1,32}\b',
                    score=0.9,
                ),
                Pattern(
                    name="json_employee_id_field",
                    regex=r'(?i)(?<="employee_id": )[\w-]{1,32}\b',
                    score=0.9,
                ),
                Pattern(
                    name="labelled_id_field",
                    regex=r"(?i)(?<=id: )[\w-]{1,32}\b",
                    score=0.9,
                ),
            ],
        )
    )

    # Custom recognizer: Card CVV / CVC security codes
    # Example: "cvv: 482" -> matches "482"
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="CVV",
            patterns=[
                Pattern(
                    name="labelled_card_security_code",
                    regex=r"(?i)(?<=cvv: )\d{3,4}\b",
                    score=0.9,
                ),
                Pattern(
                    name="labelled_cvc",
                    regex=r"(?i)(?<=cvc: )\d{3,4}\b",
                    score=0.9,
                ),
                Pattern(
                    name="labelled_security_code",
                    regex=r"(?i)(?<=security code: )\d{3,4}\b",
                    score=0.9,
                ),
            ],
        )
    )
    return analyzer


def warmup_pii_analyzer() -> None:
    """
    Pre-loads the spaCy/Presidio model during FastAPI startup (lifespan)
    so the very first user request does not experience a cold-start delay.
    """
    _analyzer()


# ---------------------------------------------------------------------------
# 2. AUTHORIZATION & DETECTION HELPERS
# ---------------------------------------------------------------------------
def has_pii_access(token_payload: dict[str, Any]) -> bool:
    """
    Checks whether a decoded Keycloak JWT grants permission to restore raw PII.

    Example:
        token_payload = {"realm_access": {"roles": ["user", "openrag-pii-access"]}}
        has_pii_access(token_payload)  # -> True
    """
    realm_access = token_payload.get("realm_access")
    roles = realm_access.get("roles", []) if isinstance(realm_access, dict) else []
    return isinstance(roles, list) and PII_ACCESS_ROLE in roles


def _token_spans(text: str) -> list[tuple[int, int]]:
    """
    Returns (start, end) character index ranges of existing vault tokens.
    Used to guarantee idempotency so masking never corrupts existing tokens.

    Example:
        _token_spans("Hi [PII_PERSON_ABC_1]")  # -> [(3, 21)]
    """
    return [match.span() for match in _TOKEN_PATTERN.finditer(text)]


def _overlaps(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    """
    Returns True if the range [start, end) overlaps any existing range in spans.
    """
    return any(not (end <= s or start >= e) for s, e in spans)


def _detect_pii(text: str) -> list[Any]:
    """
    Runs Presidio analysis synchronously (CPU-bound).
    Filters results to _PII_ENTITIES and sorts them from left to right,
    preferring the longest match when two entities start at the same index.
    """
    try:
        findings = _analyzer().analyze(
            text=text,
            language="en",
            score_threshold=0.65,
        )
    except Exception as exc:
        raise PIIVaultError("Could not safely detect sensitive text.") from exc

    findings = [
        finding
        for finding in findings
        if finding.entity_type in _PII_ENTITIES
    ]
    return sorted(
        findings,
        key=lambda finding: (finding.start, -(finding.end - finding.start)),
    )


def redact_pii_for_history(text: str) -> str:
    """
    Permanently redacts PII WITHOUT storing anything in Redis.
    Used when loading older stored chat messages where the 5-minute TTL
    has already expired.

    Example:
        Input:  "Call Rahul at 9876543210"
        Output: "Call [REDACTED_PERSON] at [REDACTED_PHONE_NUMBER]"
    """
    if not text:
        return text
    masked = []
    cursor = 0
    for finding in _detect_pii(text):
        if finding.start < cursor:
            continue
        entity = re.sub(r"[^A-Z0-9_]", "_", finding.entity_type.upper())
        masked.extend((text[cursor:finding.start], f"[REDACTED_{entity}]"))
        cursor = finding.end
    if cursor == 0:
        return text
    masked.append(text[cursor:])
    return "".join(masked)


# ---------------------------------------------------------------------------
# 3. REDIS CLIENT & EPHEMERAL TOKEN VAULT
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _redis_client() -> redis.Redis:
    """
    Creates and caches a single async Redis client using REDIS_URL.
    """
    url = os.getenv("REDIS_URL")
    if not url:
        raise PIIVaultError("PII token vault is not configured.")
    return redis.Redis.from_url(url, decode_responses=True)


class PIITokenVault:
    """
    Short-lived, per-request privacy vault that replaces PII with scoped
    placeholders before text reaches an LLM, stores the Fernet-encrypted
    originals in Redis with a TTL, and restores them only for authorized users.
    """

    def __init__(
        self,
        user_id: str,
        thread_id: str,
        *,
        client: Any = None,
        ttl_seconds: int = PII_VAULT_TTL_SECONDS,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("PII vault TTL must be greater than zero.")
        # Hash user_id + thread_id so raw IDs never appear in Redis key names.
        scope = hashlib.sha256(f"{user_id}:{thread_id}".encode()).hexdigest()
        self.key = f"openrag:pii:{scope}:{uuid.uuid4().hex}"
        self.client = client if client is not None else _redis_client()
        self.ttl_seconds = ttl_seconds
        self._token_scope = uuid.uuid4().hex.upper()
        self._tokens_by_value: dict[str, str] = {}
        self._next_token_by_entity: dict[str, int] = {}

    async def mask_text(self, text: str) -> str:
        """
        Detects PII in text (in a worker thread so FastAPI's async event loop
        never blocks), skips existing vault tokens, encrypts each unique value
        into Redis, and returns the masked string.

        Example:
            Input:  "My PAN is ABCDE1234F and email is rahul@example.com"
            Output: "My PAN is [PII_PAN_<SCOPE>_1] and email is [PII_EMAIL_ADDRESS_<SCOPE>_1]"
        """
        if not text:
            return text

        try:
            # Offload CPU-bound Presidio/spaCy work to a thread pool
            findings = await run_in_threadpool(_detect_pii, text)
            existing_tokens = _token_spans(text)

            masked = []
            cursor = 0
            for finding in findings:
                if finding.start < cursor:
                    continue
                # Never re-mask parts of an existing [PII_...] placeholder
                if _overlaps(finding.start, finding.end, existing_tokens):
                    continue

                original = text[finding.start:finding.end]
                token = self._tokens_by_value.get(original)
                if token is None:
                    entity = re.sub(r"[^A-Z0-9_]", "_", finding.entity_type.upper())
                    number = self._next_token_by_entity.get(entity, 0) + 1
                    self._next_token_by_entity[entity] = number
                    token = f"[PII_{entity}_{self._token_scope}_{number}]"
                    self._tokens_by_value[original] = token
                    await self._store(token, original)

                masked.extend((text[cursor:finding.start], token))
                cursor = finding.end

            if cursor == 0:
                return text
            masked.append(text[cursor:])
            return "".join(masked)
        except PIIVaultError:
            raise
        except Exception as exc:
            raise PIIVaultError("Could not safely mask sensitive text.") from exc

    async def mask_value(self, value: Any) -> Any:
        """
        Recursively masks PII inside strings, lists, tuples, dicts, or
        LangChain-style message objects (content, tool_calls, etc.).
        """
        if isinstance(value, str):
            return await self.mask_text(value)
        if hasattr(value, "content"):
            updates = {"content": await self.mask_value(value.content)}
            for field in ("tool_calls", "invalid_tool_calls", "additional_kwargs"):
                field_value = getattr(value, field, None)
                if field_value:
                    updates[field] = await self.mask_value(field_value)
            model_copy = getattr(value, "model_copy", None)
            if model_copy is not None:
                return model_copy(update=updates)
            return value.copy(update=updates)
        if isinstance(value, list):
            return [await self.mask_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple([await self.mask_value(item) for item in value])
        if isinstance(value, dict):
            return {
                key: await self.mask_value(item)
                for key, item in value.items()
            }
        return value

    async def restore_value(self, value: Any) -> Any:
        """
        Recursively restores vault tokens back to original values inside
        strings, lists, tuples, or dicts.
        """
        if isinstance(value, str):
            return await self._restore_text(value)
        if isinstance(value, list):
            return [await self.restore_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple([await self.restore_value(item) for item in value])
        if isinstance(value, dict):
            return {
                key: await self.restore_value(item)
                for key, item in value.items()
            }
        return value

    async def restore_text(self, text: str) -> str:
        """
        Public wrapper that swaps [PII_...] placeholders in text back to the
        decrypted original values stored in Redis.
        """
        return await self._restore_text(text)

    async def load_token_map(self, *, refresh_ttl: bool = True) -> dict[str, str]:
        """
        Fetches and decrypts the entire Redis hash into local memory in one
        round trip (and optionally refreshes the TTL). Ideal for streaming
        responses so chunks never leak raw tokens if TTL expires mid-stream.
        """
        try:
            async with self.client.pipeline(transaction=True) as pipeline:
                pipeline.hgetall(self.key)
                if refresh_ttl:
                    pipeline.expire(self.key, self.ttl_seconds)
                results = await pipeline.execute()
            values = results[0] or {}
            fernet = self._fernet()
            return {
                token: fernet.decrypt(
                    value if isinstance(value, bytes) else value.encode("ascii")
                ).decode("utf-8")
                for token, value in values.items()
            }
        except Exception as exc:
            raise PIIVaultError("Could not access the PII token vault.") from exc

    async def _restore_text(self, text: str) -> str:
        """
        Internal helper: skips Redis entirely if no [PII_...] token is present;
        otherwise loads the decrypted token map and substitutes matches.
        """
        if not _TOKEN_PATTERN.search(text):
            return text
        restored_values = await self.load_token_map(refresh_ttl=False)
        return _TOKEN_PATTERN.sub(
            lambda match: restored_values.get(match.group(0), match.group(0)),
            text,
        )

    async def _store(self, token: str, original: str) -> None:
        """
        Encrypts a single original value using MultiFernet and writes it to
        Redis atomically with an expiration TTL via a transactional pipeline.
        """
        try:
            encrypted_value = self._fernet().encrypt(
                original.encode("utf-8")
            ).decode("ascii")
            async with self.client.pipeline(transaction=True) as pipeline:
                pipeline.hset(self.key, token, encrypted_value)
                pipeline.expire(self.key, self.ttl_seconds)
                await pipeline.execute()
        except Exception as exc:
            raise PIIVaultError(
                "Could not store sensitive text in the PII token vault."
            ) from exc

    @staticmethod
    @lru_cache(maxsize=1)
    def _fernet() -> MultiFernet:
        """
        Reads PII_VAULT_ENCRYPTION_KEY as a comma-separated list of Fernet keys
        ("new_key,old_key") to support zero-downtime key rotation.
        New values are encrypted with the first key; older values can still be
        decrypted with any key in the list until their TTL expires.
        """
        raw_keys = os.getenv("PII_VAULT_ENCRYPTION_KEY", "")
        keys = [k.strip() for k in raw_keys.split(",") if k.strip()]
        if not keys:
            raise PIIVaultError("PII token vault encryption is not configured.")
        try:
            return MultiFernet([Fernet(k.encode("ascii")) for k in keys])
        except (ValueError, UnicodeEncodeError) as exc:
            raise PIIVaultError("PII token vault encryption key is invalid.") from exc