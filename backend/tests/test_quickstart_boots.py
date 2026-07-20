"""The README's documented quick start must actually boot.

This is a regression guard for a self-inflicted outage: fail-closed checks
were added for COOKIE_SECURE and CORS_ORIGINS while docker-compose.yml
hardcoded ENV=production, so `cp .env.example .env && docker compose up`
-- the only documented first run -- was rejected by the app's own validator.

Rather than restate the config here (which would drift), these tests parse
the real .env.example and docker-compose.yml that ship in the repo.
"""
import pathlib

import pytest
import yaml

from app.core.config import Settings

REPO = pathlib.Path(__file__).resolve().parents[2]
ENV_EXAMPLE = REPO / ".env.example"
COMPOSE = REPO / "docker-compose.yml"


def _parse_env_example() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        values[key.strip()] = val.strip()
    return values


@pytest.fixture(scope="module")
def env_example() -> dict[str, str]:
    assert ENV_EXAMPLE.is_file(), f"missing {ENV_EXAMPLE}"
    return _parse_env_example()


@pytest.fixture(scope="module")
def compose() -> dict:
    assert COMPOSE.is_file(), f"missing {COMPOSE}"
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_compose_does_not_hardcode_production(compose):
    """A localhost demo is not production; hardcoding it there means the
    documented first run trips every TLS/CORS check."""
    env_value = str(compose["services"]["backend"]["environment"]["ENV"])
    assert env_value != "production", (
        "docker-compose.yml pins ENV=production, so the quick start cannot "
        "satisfy COOKIE_SECURE/CORS_ORIGINS and the backend refuses to boot"
    )
    assert "${ENV" in env_value, "ENV should come from the environment"


def test_quickstart_settings_actually_boot(env_example):
    """Simulate `cp .env.example .env` + compose defaults, with only the
    secrets a user is told to generate filled in."""
    Settings(
        ENV=env_example.get("ENV", "dev"),
        SECRET_KEY="a" * 64,          # user runs: openssl rand -hex 32
        QDRANT_API_KEY="q" * 64,      # user runs: openssl rand -hex 32
        COOKIE_SECURE=env_example["COOKIE_SECURE"].lower() == "true",
        CORS_ORIGINS=env_example["CORS_ORIGINS"],
        BCRYPT_ROUNDS=int(env_example["BCRYPT_ROUNDS"]),
        LLM_BASE_URL=env_example["LLM_BASE_URL"],
        ALLOW_EXTERNAL_LLM=env_example["ALLOW_EXTERNAL_LLM"].lower() == "true",
        _env_file=None,
    )  # must not raise


def test_env_example_stays_local_first(env_example):
    """The shipped defaults must not send memories off-box."""
    assert env_example["ALLOW_EXTERNAL_LLM"].lower() == "false"
    assert "://ollama" in env_example["LLM_BASE_URL"]


def test_switching_to_production_still_fails_closed(env_example):
    """The unbreaking above must not have weakened the guarantees: the same
    .env.example values with ENV=production must still be rejected."""
    with pytest.raises(ValueError):
        Settings(
            ENV="production",
            SECRET_KEY="a" * 64,
            QDRANT_API_KEY="q" * 64,
            COOKIE_SECURE=env_example["COOKIE_SECURE"].lower() == "true",
            CORS_ORIGINS=env_example["CORS_ORIGINS"],
            BCRYPT_ROUNDS=int(env_example["BCRYPT_ROUNDS"]),
            LLM_BASE_URL=env_example["LLM_BASE_URL"],
            _env_file=None,
        )
