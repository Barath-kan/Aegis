import time

import pytest

from app.core.security import (
    create_access_token,
    decode_access_token,
    dummy_hash,
    hash_password,
    verify_password,
)


class TestPasswords:
    def test_roundtrip(self):
        h = hash_password("correct horse battery staple")
        assert verify_password("correct horse battery staple", h)
        assert not verify_password("wrong", h)

    def test_hashes_are_salted(self):
        assert hash_password("same") != hash_password("same")

    def test_over_72_bytes_rejected_not_truncated(self):
        with pytest.raises(ValueError):
            hash_password("x" * 73)
        # verify path: never raises, just fails
        h = hash_password("x" * 72)
        assert not verify_password("x" * 73, h)

    def test_multibyte_password_byte_limit(self):
        # 25 four-byte emoji = 100 bytes > 72
        with pytest.raises(ValueError):
            hash_password("🔥" * 25)

    def test_dummy_hash_verifies_nothing_useful(self):
        assert not verify_password("", dummy_hash())
        assert not verify_password("password", dummy_hash())


class TestJWT:
    def test_roundtrip(self):
        token = create_access_token("some-user-id")
        assert decode_access_token(token) == "some-user-id"

    def test_expired_token_rejected(self):
        token = create_access_token("u", expires_minutes=-1)
        assert decode_access_token(token) is None

    def test_garbage_rejected(self):
        assert decode_access_token("not.a.jwt") is None
        assert decode_access_token("") is None

    def test_tampered_token_rejected(self):
        token = create_access_token("u")
        assert decode_access_token(token[:-2] + "xx") is None

    def test_wrong_issuer_rejected(self):
        from jose import jwt as jose_jwt

        from app.core.config import settings

        forged = jose_jwt.encode(
            {"sub": "u", "exp": time.time() + 600, "iss": "evil"},
            settings.SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        assert decode_access_token(forged) is None
