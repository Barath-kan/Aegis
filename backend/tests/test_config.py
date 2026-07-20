import pytest

from app.core.config import Settings


def _prod(**overrides):
    """Valid production settings, minus whatever the test invalidates."""
    kwargs = {
        "ENV": "production",
        "SECRET_KEY": "a" * 64,
        "QDRANT_API_KEY": "k",
        "COOKIE_SECURE": True,
        # The test env exports BCRYPT_ROUNDS=4; a production Settings must be
        # built with the real cost or the fail-closed check trips.
        "BCRYPT_ROUNDS": 12,
        "_env_file": None,
    }
    kwargs.update(overrides)
    return Settings(**kwargs)


def test_production_refuses_placeholder_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        _prod(SECRET_KEY="CHANGE_ME_generate_with_openssl_rand_hex_32")


def test_production_refuses_short_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        _prod(SECRET_KEY="short")


def test_production_requires_qdrant_key():
    with pytest.raises(ValueError, match="QDRANT_API_KEY"):
        _prod(QDRANT_API_KEY="")


def test_production_requires_strong_bcrypt_cost():
    # The suite runs at cost 4; production must never inherit that.
    with pytest.raises(ValueError, match="BCRYPT_ROUNDS"):
        _prod(BCRYPT_ROUNDS=4)


def test_production_requires_secure_cookie():
    # Without Secure, the session cookie ships over plain HTTP.
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        _prod(COOKIE_SECURE=False)


def test_fully_configured_production_boots():
    s = _prod()
    assert s.ENV == "production" and s.COOKIE_SECURE is True


def test_dev_does_not_require_secure_cookie():
    # Local HTTP development must stay frictionless.
    s = Settings(ENV="dev", COOKIE_SECURE=False, _env_file=None)
    assert s.COOKIE_SECURE is False


def test_dev_boots_with_defaults():
    s = Settings(ENV="dev", _env_file=None)
    assert s.RETRIEVAL_TOP_K <= s.RETRIEVAL_FETCH_K


def test_topk_must_not_exceed_fetchk():
    with pytest.raises(ValueError, match="RETRIEVAL_TOP_K"):
        Settings(RETRIEVAL_TOP_K=50, RETRIEVAL_FETCH_K=10, _env_file=None)


def test_temperature_bounds():
    with pytest.raises(ValueError, match="LLM_TEMPERATURE"):
        Settings(LLM_TEMPERATURE=9.9, _env_file=None)
