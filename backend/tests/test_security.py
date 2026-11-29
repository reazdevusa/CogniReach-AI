"""Unit tests for app.core.security — hashing, tokens, unsubscribe signing."""
import uuid

import jwt
import pytest

from app.config import settings
from app.core.security import (
    create_access_token, create_reset_token, decode_access_token,
    decode_reset_token, hash_password, unsub_signature, verify_password,
    verify_unsub_signature,
)


class TestPasswords:
    def test_hash_verify_roundtrip(self):
        h = hash_password("correct horse battery")
        assert verify_password("correct horse battery", h)

    def test_wrong_password_rejected(self):
        h = hash_password("correct horse battery")
        assert not verify_password("wrong", h)

    def test_long_password_truncated_not_rejected(self):
        long_pw = "x" * 200  # bcrypt's 72-byte limit must not explode
        h = hash_password(long_pw)
        assert verify_password(long_pw, h)

    def test_malformed_hash_returns_false(self):
        assert not verify_password("anything", "not-a-bcrypt-hash")


class TestAccessTokens:
    def test_roundtrip(self):
        uid, tid = uuid.uuid4(), uuid.uuid4()
        token = create_access_token(uid, tid, "admin")
        payload = decode_access_token(token)
        assert payload["sub"] == str(uid)
        assert payload["tid"] == str(tid)
        assert payload["role"] == "admin"

    def test_tampered_token_rejected(self):
        token = create_access_token(uuid.uuid4(), uuid.uuid4(), "admin")
        with pytest.raises(jwt.PyJWTError):
            decode_access_token(token[:-2] + "xx")

    def test_wrong_secret_rejected(self):
        token = jwt.encode({"sub": "x"}, "other-secret", algorithm="HS256")
        with pytest.raises(jwt.PyJWTError):
            decode_access_token(token)


class TestResetTokens:
    def test_roundtrip(self):
        uid = uuid.uuid4()
        assert decode_reset_token(create_reset_token(uid)) == uid

    def test_access_token_rejected_as_reset(self):
        token = create_access_token(uuid.uuid4(), uuid.uuid4(), "admin")
        with pytest.raises(jwt.InvalidTokenError):
            decode_reset_token(token)


class TestUnsubSignature:
    def test_roundtrip(self):
        lid = uuid.uuid4()
        assert verify_unsub_signature(lid, unsub_signature(lid))

    def test_wrong_lead_rejected(self):
        lid = uuid.uuid4()
        assert not verify_unsub_signature(uuid.uuid4(), unsub_signature(lid))

    def test_tampered_sig_rejected(self):
        lid = uuid.uuid4()
        assert not verify_unsub_signature(lid, "0" * 32)
