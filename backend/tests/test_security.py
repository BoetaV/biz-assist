import uuid

import jwt
import pytest

from app.core.security import create_token, decode_token, hash_password, verify_password


def test_password_hash_roundtrip() -> None:
    h = hash_password("correct horse")
    assert h != "correct horse"
    assert verify_password("correct horse", h)
    assert not verify_password("wrong horse", h)


def test_verify_against_missing_hash_is_false() -> None:
    assert not verify_password("anything", None)


def test_token_roundtrip() -> None:
    uid = uuid.uuid4()
    assert decode_token(create_token(uid, "access"), "access") == uid
    assert decode_token(create_token(uid, "refresh"), "refresh") == uid


def test_refresh_token_cannot_be_used_as_access() -> None:
    token = create_token(uuid.uuid4(), "refresh")
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(token, "access")


def test_tampered_token_rejected() -> None:
    token = create_token(uuid.uuid4(), "access")
    forged = jwt.encode(
        {"sub": str(uuid.uuid4()), "typ": "access", "exp": 9999999999},
        "some-other-secret-that-is-long-enough!!",
        algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(token[:-2] + "xx", "access")
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(forged, "access")
