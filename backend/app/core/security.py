import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.exceptions import AuthenticationError, AuthorizationError

VALID_ROLES = frozenset({"admin", "editor", "viewer"})
_DEV_EPHEMERAL_KEY = os.urandom(32).hex()


@dataclass(frozen=True)
class TokenPayload:
    user_id: str
    tenant_id: str
    role: str
    email: str


def resolve_signing_secret(configured_secret: str, app_env: str = "development") -> str:
    """Returns the JWT signing key, enforcing explicit secret configuration in production."""
    secret = configured_secret.strip()
    if secret:
        return secret
    if app_env == "production":
        raise ValueError("APP_SECRET_KEY must be configured in production.")
    return _DEV_EPHEMERAL_KEY


def hash_password(password: str) -> str:
    """Hashes a plaintext password with a random 16-byte salt using scrypt."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = os.urandom(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifies a plaintext password against a stored scrypt hash in constant time."""
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    candidate = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(candidate, expected)


def create_access_token(
    *,
    user_id: str,
    tenant_id: str,
    role: str,
    email: str,
    secret_key: str,
    expires_minutes: int = 1440,
) -> str:
    """Issues a signed HS256 JWT with tenant, user, and role claims."""
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "role": role,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_access_token(token: str, secret_key: str) -> TokenPayload:
    """Validates and decodes an HS256 JWT into a typed TokenPayload."""
    try:
        decoded = jwt.decode(token, secret_key, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Access token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid access token.") from exc

    user_id = str(decoded.get("sub", "")).strip()
    tenant_id = str(decoded.get("tenant_id", "")).strip()
    role = str(decoded.get("role", "")).strip()
    email = str(decoded.get("email", "")).strip()

    if not user_id or not tenant_id or role not in VALID_ROLES:
        raise AuthenticationError("Token claims are malformed.")

    return TokenPayload(user_id=user_id, tenant_id=tenant_id, role=role, email=email)


def assert_role(role: str, allowed_roles: tuple[str, ...]) -> None:
    """Raises AuthorizationError when the caller role is not permitted."""
    if role not in allowed_roles:
        raise AuthorizationError(
            f"Role '{role}' is not permitted to perform this operation."
        )
