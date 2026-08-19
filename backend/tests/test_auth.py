import time, pytest
from app.auth import hash_password, verify_password, create_access_token, decode_token

def test_hash_verify_roundtrip():
    h = hash_password("s3cret")
    assert h.startswith("pbkdf2$")
    assert verify_password("s3cret", h)
    assert not verify_password("wrong", h)

def test_verify_bad_stored_is_false():
    assert not verify_password("x", "not-a-valid-hash")

def test_token_roundtrip():
    # NOTE: uses a real-time-relative `now` rather than the brief's literal
    # `1_000_000` (Jan 1970). PyJWT's decode_token validates `exp` against
    # actual wall-clock time.time(), not the `now` passed at token creation,
    # so a fixed epoch offset of 1_000_000 always yields an exp far in the
    # past on any real calendar date and would spuriously raise
    # ExpiredSignatureError here. Using a live timestamp preserves the
    # test's intent (freshly minted token decodes successfully).
    tok = create_access_token("admin", "admin", now=int(time.time()))
    claims = decode_token(tok)
    assert claims["sub"] == "admin" and claims["role"] == "admin"

def test_expired_token_raises():
    tok = create_access_token("admin", "admin", now=1)  # exp far in the past
    with pytest.raises(Exception):
        decode_token(tok)
