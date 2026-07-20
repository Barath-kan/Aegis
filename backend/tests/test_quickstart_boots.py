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


def _quickstart(env_example, **overrides):
    """Exactly what `cp .env.example .env && docker compose up` produces:
    compose pins ENV=production, the user generates the two secrets."""
    kwargs = dict(
        ENV=str(yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
                ["services"]["backend"]["environment"]["ENV"]),
        SECRET_KEY="a" * 64,          # user runs: openssl rand -hex 32
        QDRANT_API_KEY="q" * 64,      # user runs: openssl rand -hex 32
        COOKIE_SECURE=env_example["COOKIE_SECURE"].lower() == "true",
        TRUST_LOOPBACK_COOKIE=env_example["TRUST_LOOPBACK_COOKIE"].lower() == "true",
        CORS_ORIGINS=env_example["CORS_ORIGINS"],
        BCRYPT_ROUNDS=int(env_example["BCRYPT_ROUNDS"]),
        LLM_BASE_URL=env_example["LLM_BASE_URL"],
        ALLOW_EXTERNAL_LLM=env_example["ALLOW_EXTERNAL_LLM"].lower() == "true",
        _env_file=None,
    )
    kwargs.update(overrides)
    return Settings(**kwargs)


def test_compose_pins_production(compose):
    """Every fail-closed check and the hiding of /docs are gated on
    ENV == 'production'. Defaulting compose to dev would silently disable
    all of them for the one command the README tells people to run."""
    assert str(compose["services"]["backend"]["environment"]["ENV"]) == "production"


def test_quickstart_boots(env_example):
    """The documented first run must actually start."""
    s = _quickstart(env_example)
    assert s.ENV == "production"


def test_quickstart_keeps_docs_hidden(env_example):
    """The carve-out must not re-expose the API surface: main.py gates
    docs_url/openapi_url on ENV != 'production'."""
    assert _quickstart(env_example).ENV == "production"


def test_quickstart_still_enforces_every_other_guarantee(env_example):
    """The loopback carve-out covers exactly two things (Secure flag and
    localhost origins). Everything else must still fail closed."""
    for bad in [
        {"SECRET_KEY": "CHANGE_ME_generate_with_openssl_rand_hex_32"},
        {"SECRET_KEY": "short"},
        {"QDRANT_API_KEY": ""},
        {"BCRYPT_ROUNDS": 4},
        {"LLM_BASE_URL": "https://api.openai.com/v1"},
        {"CORS_ORIGINS": "*"},
    ]:
        with pytest.raises(ValueError):
            _quickstart(env_example, **bad)


def test_loopback_carveout_cannot_cover_a_public_origin(env_example):
    """Using the carve-out to dodge TLS on a real domain must be rejected."""
    with pytest.raises(ValueError, match="non-loopback"):
        _quickstart(env_example, CORS_ORIGINS="https://aegis.example.com")


def test_without_carveout_localhost_is_still_rejected(env_example):
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        _quickstart(env_example, TRUST_LOOPBACK_COOKIE=False)


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost.attacker.com",   # suffix attack
        "http://evil.com/?x=localhost",    # substring in the query
        "https://localhost.evil.co",
        "http://127.0.0.1.attacker.com",
        "http://notlocalhost",
    ],
)
def test_loopback_matcher_is_not_substring_matching(env_example, origin):
    """A `"localhost" in origin` check would accept every one of these, and a
    browser will send them as a real Origin header from an attacker page."""
    with pytest.raises(ValueError, match="non-loopback"):
        _quickstart(env_example, CORS_ORIGINS=origin)


def test_readme_documents_the_carveout():
    """A flag that silently makes the quick start work, but that nobody is
    told to turn off, is how a loopback demo ends up on a public domain."""
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "TRUST_LOOPBACK_COOKIE" in readme


def test_env_example_stays_local_first(env_example):
    """The shipped defaults must not send memories off-box."""
    assert env_example["ALLOW_EXTERNAL_LLM"].lower() == "false"
    assert "://ollama" in env_example["LLM_BASE_URL"]
