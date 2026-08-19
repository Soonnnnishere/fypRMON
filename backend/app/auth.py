"""Auth: pbkdf2 password hashing + PyJWT HS256 access tokens + FastAPI deps."""
import hashlib
import os
import secrets
import time

import jwt
from fastapi import Depends, Header, HTTPException

JWT_SECRET = os.environ.get("RMON_JWT_SECRET", "dev-insecure-secret-change-me")
JWT_ALG = "HS256"
TOKEN_TTL_SECONDS = 12 * 3600
_PBKDF2_ITERS = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERS)
    return f"pbkdf2${_PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 bytes.fromhex(salt_hex), int(iters))
        return secrets.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def create_access_token(username: str, role: str, *, now: int | None = None) -> str:
    iat = int(time.time()) if now is None else now
    payload = {"sub": username, "role": role, "iat": iat, "exp": iat + TOKEN_TTL_SECONDS}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def decode_token(token: str) -> dict:
    """Decode + verify signature and expiry. Raises on invalid/expired."""
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])


def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = decode_token(authorization.split(" ", 1)[1])
    except Exception:
        raise HTTPException(status_code=401, detail="invalid or expired token")
    return {"username": claims["sub"], "role": claims["role"]}


def require_role(*roles: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="insufficient role")
        return user
    return dep
