"""Central application configuration — 12-factor, fail-closed.

Every value is env-driven (see /.env.example). Production boot REFUSES
placeholder or weak secrets rather than degrading silently.
"""
from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKER = "CHANGE_ME"


def _is_loopback_origin(origin: str) -> bool:
    from urllib.parse import urlparse

    host = (urlparse(origin).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- App ---
    APP_NAME: str = "Aegis"
    API_V1_PREFIX: str = "/api/v1"
    ENV: Literal["dev", "test", "production"] = "dev"
    DEBUG: bool = False
    CORS_ORIGINS: str = "http://localhost:3000"
    LOG_LEVEL: str = "INFO"

    # --- Security ---
    SECRET_KEY: str = "CHANGE_ME_generate_with_openssl_rand_hex_32"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8  # 8h
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "aegis-api"
    COOKIE_NAME: str = "aegis_access"
    COOKIE_SECURE: bool = False  # set true behind TLS
    # Narrow escape hatch for the loopback quick start: permits COOKIE_SECURE
    # =false and localhost CORS origins under ENV=production, and ONLY when
    # every configured origin is loopback. Secrets, bcrypt cost, Qdrant auth,
    # LLM egress, and hidden /docs stay enforced regardless.
    TRUST_LOOPBACK_COOKIE: bool = False
    # bcrypt work factor. 12 is the production floor (enforced below); the
    # test suite lowers it, since ~170 hashes at cost 12 dominate its runtime.
    BCRYPT_ROUNDS: int = 12
    RATE_LIMIT_AUTH: str = "10/minute"
    RATE_LIMIT_CHAT: str = "30/minute"
    RATE_LIMIT_INGEST: str = "20/minute"

    # --- Postgres ---
    DATABASE_URL: str = "postgresql+psycopg2://aegis:aegis@postgres:5432/aegis"

    # --- Qdrant ---
    QDRANT_URL: str = "http://qdrant:6333"
    QDRANT_API_KEY: str = ""
    QDRANT_COLLECTION: str = "aegis_memories"
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIM: int = 384

    # --- LLM (OpenAI-compatible; defaults to local Ollama for privacy) ---
    LLM_BASE_URL: str = "http://ollama:11434/v1"
    LLM_API_KEY: str = "ollama"  # ignored by Ollama, required by client
    LLM_MODEL: str = "llama3.1:8b"
    LLM_TEMPERATURE: float = 0.4
    LLM_TIMEOUT_SECONDS: float = 120.0
    # The README's core promise is that no memory text leaves the pod. Pointing
    # LLM_BASE_URL at a hosted API silently breaks that, so production requires
    # an explicit, auditable opt-in (see _fail_closed).
    ALLOW_EXTERNAL_LLM: bool = False

    # --- Ingestion ---
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 120
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024
    MAX_TEXT_CHARS: int = 2_000_000

    # --- Retrieval / memory weighting ---
    RETRIEVAL_TOP_K: int = 6           # chunks handed to the LLM
    RETRIEVAL_FETCH_K: int = 24        # over-fetch before re-scoring
    RECENCY_HALF_LIFE_YEARS: float = 5.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def _llm_is_local(self) -> bool:
        """True when LLM_BASE_URL points inside the pod / at the local host.

        Compose service names (http://ollama:11434) are single-label hosts with
        no dot, which cannot be public DNS — that plus loopback covers every
        in-pod topology this project ships.
        """
        from urllib.parse import urlparse

        host = (urlparse(self.LLM_BASE_URL).hostname or "").lower()
        if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}:
            return True
        return "." not in host and host != ""

    @model_validator(mode="after")
    def _fail_closed(self) -> "Settings":
        if self.ENV == "production":
            if _PLACEHOLDER_MARKER in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "Refusing to start in production with a placeholder/short "
                    "SECRET_KEY. Generate one: openssl rand -hex 32"
                )
            if not self.QDRANT_API_KEY:
                raise ValueError(
                    "Refusing to start in production without QDRANT_API_KEY."
                )
            if self.BCRYPT_ROUNDS < 12:
                raise ValueError(
                    "Refusing to start in production with BCRYPT_ROUNDS < 12."
                )
            if not self._llm_is_local and not self.ALLOW_EXTERNAL_LLM:
                # Privacy is the product's central claim; breaking it must be
                # a deliberate, visible act rather than a config typo.
                raise ValueError(
                    f"LLM_BASE_URL ({self.LLM_BASE_URL}) is not a local/"
                    "in-pod endpoint. Sending memories to a third-party API "
                    "breaks the data-sovereignty guarantee. Set "
                    "ALLOW_EXTERNAL_LLM=true to override deliberately."
                )
            # A wildcard is never acceptable alongside credentialed cookies,
            # loopback opt-in or not.
            if "*" in self.cors_origin_list:
                raise ValueError(
                    "Refusing to start in production with CORS_ORIGINS=*. "
                    "A wildcard origin is unsafe with credentialed cookies."
                )
            non_loopback = [
                o for o in self.cors_origin_list if not _is_loopback_origin(o)
            ]
            if self.TRUST_LOOPBACK_COOKIE and non_loopback:
                # The carve-out is for loopback deployments only; mixing in a
                # public origin means it is being used to dodge TLS.
                raise ValueError(
                    "TRUST_LOOPBACK_COOKIE is set but CORS_ORIGINS contains "
                    f"non-loopback origins {non_loopback}. The loopback "
                    "carve-out cannot be used for a public deployment."
                )
            if not self.TRUST_LOOPBACK_COOKIE and not non_loopback:
                raise ValueError(
                    f"Refusing to start in production with CORS_ORIGINS="
                    f"{self.cors_origin_list}. Localhost origins mean "
                    "CORS_ORIGINS was never configured. For the loopback "
                    "quick start, set TRUST_LOOPBACK_COOKIE=true."
                )
            if not self.COOKIE_SECURE and not self.TRUST_LOOPBACK_COOKIE:
                # Without Secure, the session cookie is transmitted over plain
                # HTTP — defeating the httpOnly-cookie model entirely. Fail
                # closed rather than silently shipping sessions in the clear.
                raise ValueError(
                    "Refusing to start in production with COOKIE_SECURE=false. "
                    "Serve the API over TLS and set COOKIE_SECURE=true, or set "
                    "TRUST_LOOPBACK_COOKIE=true for a loopback-only deployment."
                )
        if self.RETRIEVAL_TOP_K > self.RETRIEVAL_FETCH_K:
            raise ValueError("RETRIEVAL_TOP_K must be <= RETRIEVAL_FETCH_K")
        if not (0.0 <= self.LLM_TEMPERATURE <= 2.0):
            raise ValueError("LLM_TEMPERATURE must be within [0, 2]")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
