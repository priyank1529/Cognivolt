import base64
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt


def _to_base64url(n: int) -> str:
    """Convert a large integer to a base64url-encoded string (for JWK n/e fields)."""
    length = (n.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(n.to_bytes(length, "big")).rstrip(b"=").decode()


@pytest.fixture(scope="session")
def rsa_key_pair() -> tuple[rsa.RSAPrivateKey, list[dict]]:  # type: ignore[type-arg]
    """Generate a RSA-2048 key pair once per test session.

    Returns (private_key, [public_jwk]) where public_jwk is a JWK dict
    that can be used as a mock JWKS response.
    """
    private_key = rsa.generate_private_key(
        public_exponent=65537, key_size=2048, backend=default_backend()
    )
    pub = private_key.public_key().public_numbers()
    public_jwk: dict[str, str] = {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": "test-key-1",
        "n": _to_base64url(pub.n),
        "e": _to_base64url(pub.e),
    }
    return private_key, [public_jwk]


@pytest.fixture
def make_token(
    rsa_key_pair: tuple[rsa.RSAPrivateKey, list[dict]],  # type: ignore[type-arg]
) -> Callable[..., str]:
    """Factory fixture: returns a callable that signs RS256 test JWTs.

    Usage:
        token = make_token(user_id="uuid", email="user@example.com")
        token = make_token(user_id="uuid", email="user@example.com", expired=True)
    """
    private_key, _ = rsa_key_pair

    def _make(
        user_id: str,
        email: str,
        expired: bool = False,
        *,
        role: str = "authenticated",
        aud: str | None = None,
        iss: str | None = None,
        extra_claims: dict | None = None,
    ) -> str:
        now = datetime.now(timezone.utc)
        exp = now - timedelta(hours=1) if expired else now + timedelta(hours=1)
        payload: dict = {
            "sub": user_id,
            "email": email,
            "role": role,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        if aud is not None:
            payload["aud"] = aud
        if iss is not None:
            payload["iss"] = iss
        if extra_claims:
            payload.update(extra_claims)
        return jwt.encode(payload, private_key, algorithm="RS256")

    return _make
