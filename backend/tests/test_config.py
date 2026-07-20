import pytest

from app.core.config import Settings


def test_production_refuses_placeholder_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            ENV="production",
            SECRET_KEY="CHANGE_ME_generate_with_openssl_rand_hex_32",
            QDRANT_API_KEY="k",
            _env_file=None,
        )


def test_production_refuses_short_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(ENV="production", SECRET_KEY="short", QDRANT_API_KEY="k", _env_file=None)


def test_production_requires_qdrant_key():
    with pytest.raises(ValueError, match="QDRANT_API_KEY"):
        Settings(ENV="production", SECRET_KEY="a" * 64, QDRANT_API_KEY="", _env_file=None)


def test_dev_boots_with_defaults():
    s = Settings(ENV="dev", _env_file=None)
    assert s.RETRIEVAL_TOP_K <= s.RETRIEVAL_FETCH_K


def test_topk_must_not_exceed_fetchk():
    with pytest.raises(ValueError, match="RETRIEVAL_TOP_K"):
        Settings(RETRIEVAL_TOP_K=50, RETRIEVAL_FETCH_K=10, _env_file=None)


def test_temperature_bounds():
    with pytest.raises(ValueError, match="LLM_TEMPERATURE"):
        Settings(LLM_TEMPERATURE=9.9, _env_file=None)
