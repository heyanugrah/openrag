import ipaddress
import os
from urllib.parse import urlparse


class ProviderPolicyError(RuntimeError):
    """Raised when a remote service endpoint could receive original text."""


def _get_local_service_url(
    env_name: str,
    default_url: str,
    service_name: str,
    allowed_hostnames: set[str],
) -> str:
    url = os.getenv(env_name, default_url).strip()
    parsed = urlparse(url)
    hostname = parsed.hostname

    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ProviderPolicyError(
            f"{env_name} must be a local HTTP(S) endpoint without credentials or query parameters."
        )

    is_loopback = False
    try:
        is_loopback = ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        is_loopback = hostname.lower() in allowed_hostnames

    if not is_loopback:
        raise ProviderPolicyError(
            f"{env_name} must point to a local {service_name} service; remote endpoints are "
            "blocked because source documents contain original text."
        )

    return url.rstrip("/")


def get_local_ollama_url() -> str:
    return _get_local_service_url(
        "OLLAMA_URL",
        "http://localhost:11434",
        "Ollama",
        {"localhost", "host.docker.internal"},
    )


def get_local_qdrant_url() -> str:
    return _get_local_service_url(
        "QDRANT_URL",
        "http://localhost:6333",
        "Qdrant",
        {"localhost", "host.docker.internal", "qdrant"},
    )
