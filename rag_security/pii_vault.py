import hashlib
import os
import re
import uuid
import redis.asyncio as redis
from cryptography.fernet import Fernet
from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
from presidio_analyzer.nlp_engine import NlpEngineProvider
from functools import lru_cache
from typing import Any

PII_ACCESS_ROLE = os.getenv("PII_ACCESS_ROLE", "openrag-pii-access")
PII_VAULT_TTL_SECONDS = int(os.getenv("PII_VAULT_TTL_SECONDS", "300"))
_TOKEN_PATTERN = re.compile(r"\[PII_[A-Z0-9_]+\]")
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
    """Raised when PII cannot be protected by the short-lived token vault."""

@lru_cache(maxsize=1)
def _analyzer() -> AnalyzerEngine:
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
                )
            ],
        )
    )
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
                )
            ],
        )
    )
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
                )
            ],
        )
    )
    return analyzer


def has_pii_access(token_payload: dict[str, Any]) -> bool:
    realm_access = token_payload.get("realm_access")
    roles = realm_access.get("roles", []) if isinstance(realm_access, dict) else []
    return isinstance(roles, list) and PII_ACCESS_ROLE in roles


def _detect_pii(text: str) -> list[Any]:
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
    """Redact PII without a vault when returning older stored messages."""
    if not text:
        return text
    masked = []
    cursor = 0
    for finding in _detect_pii(text):
        if finding.start < cursor:
            continue
        entity = re.sub(r"[^A-Z0-9_]", "_", finding.entity_type.upper())
        masked.extend(
            (text[cursor:finding.start], f"[REDACTED_{entity}]")
        )
        cursor = finding.end
    if cursor == 0:
        return text
    masked.append(text[cursor:])
    return "".join(masked)


@lru_cache(maxsize=1)
def _redis_client() -> redis.Redis:
    url = os.getenv("REDIS_URL")
    if not url:
        raise PIIVaultError("PII token vault is not configured.")
    return redis.Redis.from_url(url, decode_responses=True)


class PIITokenVault:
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
        scope = hashlib.sha256(f"{user_id}:{thread_id}".encode()).hexdigest()
        self.key = f"openrag:pii:{scope}:{uuid.uuid4().hex}"
        self.client = client if client is not None else _redis_client()
        self.ttl_seconds = ttl_seconds
        self._token_scope = uuid.uuid4().hex.upper()
        self._tokens_by_value: dict[str, str] = {}
        self._next_token_by_entity: dict[str, int] = {}

    async def mask_text(self, text: str) -> str:
        if not text:
            return text

        try:
            findings = _detect_pii(text)
            masked = []
            cursor = 0
            for finding in findings:
                if finding.start < cursor:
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
        return await self._restore_text(text)

    async def _restore_text(self, text: str) -> str:
        if not _TOKEN_PATTERN.search(text):
            return text
        try:
            values = await self.client.hgetall(self.key)
            fernet = self._fernet()
            restored_values = {
                token: fernet.decrypt(
                    value if isinstance(value, bytes) else value.encode("ascii")
                ).decode("utf-8")
                for token, value in values.items()
            }
        except Exception as exc:
            raise PIIVaultError("Could not access the PII token vault.") from exc
        return _TOKEN_PATTERN.sub(
            lambda match: restored_values.get(match.group(0), match.group(0)),
            text,
        )

    async def _store(self, token: str, original: str) -> None:
        try:
            encrypted_value = self._fernet().encrypt(
                original.encode("utf-8")
            ).decode("ascii")
            async with self.client.pipeline(transaction=True) as pipeline:
                pipeline.hset(self.key, token, encrypted_value)
                pipeline.expire(self.key, self.ttl_seconds)
                await pipeline.execute()
        except Exception as exc:
            raise PIIVaultError("Could not store sensitive text in the PII token vault.") from exc

    @staticmethod
    @lru_cache(maxsize=1)
    def _fernet() -> Fernet:
        key = os.getenv("PII_VAULT_ENCRYPTION_KEY")
        if not key:
            raise PIIVaultError("PII token vault encryption is not configured.")
        try:
            return Fernet(key.encode("ascii"))
        except (ValueError, UnicodeEncodeError) as exc:
            raise PIIVaultError("PII token vault encryption key is invalid.") from exc
