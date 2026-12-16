import pytest
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import (
    assert_role,
    create_access_token,
    decode_access_token,
    hash_password,
    resolve_signing_secret,
    verify_password,
)


def test_password_hash_and_verify_roundtrip():
    hashed = hash_password("EnterprisePass!2026")
    assert hashed.startswith("scrypt$")
    assert verify_password("EnterprisePass!2026", hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("EnterprisePass!2026", "malformed-hash") is False


def test_password_min_length_enforced():
    with pytest.raises(ValueError):
        hash_password("short")


def test_jwt_create_and_decode_roundtrip():
    secret = "test-signing-secret-32-chars-minimum"
    token = create_access_token(
        user_id="user-1",
        tenant_id="tenant-1",
        role="editor",
        email="editor@acme.com",
        secret_key=secret,
        expires_minutes=60,
    )
    payload = decode_access_token(token, secret)
    assert payload.user_id == "user-1"
    assert payload.tenant_id == "tenant-1"
    assert payload.role == "editor"
    assert payload.email == "editor@acme.com"


def test_jwt_invalid_secret_rejected():
    token = create_access_token(
        user_id="user-1",
        tenant_id="tenant-1",
        role="viewer",
        email="viewer@acme.com",
        secret_key="secret-one-at-least-32-chars-long!",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(token, "secret-two-at-least-32-chars-long!")


def test_jwt_expired_rejected():
    secret = "expired-secret-key-at-least-32-chars!"
    token = create_access_token(
        user_id="user-1",
        tenant_id="tenant-1",
        role="viewer",
        email="viewer@acme.com",
        secret_key=secret,
        expires_minutes=-1,
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(token, secret)


def test_assert_role_rbac():
    assert_role("admin", ("admin", "editor"))
    with pytest.raises(AuthorizationError):
        assert_role("viewer", ("admin", "editor"))


def test_production_secret_required():
    with pytest.raises(ValueError):
        resolve_signing_secret("", app_env="production")
    assert resolve_signing_secret("my-secret", app_env="production") == "my-secret"
