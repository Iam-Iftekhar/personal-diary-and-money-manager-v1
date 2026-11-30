"""Password hashing, opaque tokens, TOTP and authenticated encryption.

Nothing here touches the database. The rule the phase depends on: a dump of the
database is not enough to sign in, because TOTP seeds are encrypted under a key
derived from ``SECRET_KEY`` and every token is stored as a digest.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import secrets
import time
from functools import lru_cache

import pyotp
import qrcode
import qrcode.image.svg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings

_hasher = PasswordHasher()

# Verified against when the address is unknown so the response time does not
# reveal whether an account exists.
_DUMMY_HASH = _hasher.hash("ifty-dummy-password-for-timing-only")

TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6
TOTP_INTERVAL = 1

RECOVERY_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
RECOVERY_CODE_COUNT = 10


# --------------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_password_dummy(password: str) -> None:
    """Spend the same work as a real verification, then discard the result."""
    try:
        _hasher.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        pass


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# ------------------------------------------------------------------------ tokens


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def fingerprint(value: str) -> str:
    """Keyed digest for values we must correlate but never store (IPs)."""
    key = get_settings().secret_key.get_secret_value().encode("utf-8")
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


# ------------------------------------------------------------------- encryption


@lru_cache(maxsize=1)
def _aead() -> AESGCM:
    secret = get_settings().secret_key.get_secret_value().encode("utf-8")
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"ifty.mfa.v1",
        info=b"totp-secret",
    ).derive(secret)
    return AESGCM(key)


def encrypt_secret(raw: bytes) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + _aead().encrypt(nonce, raw, b"totp-secret")


def decrypt_secret(blob: bytes) -> bytes:
    nonce, ciphertext = blob[:12], blob[12:]
    return _aead().decrypt(nonce, ciphertext, b"totp-secret")


# ------------------------------------------------------------------------- TOTP


def new_totp_secret() -> str:
    """160 bits, base32, as RFC 4226 recommends."""
    return pyotp.random_base32(length=32)


def totp_uri(secret: str, account_email: str) -> str:
    return pyotp.TOTP(secret, digits=TOTP_DIGITS, interval=TOTP_STEP_SECONDS).provisioning_uri(
        name=account_email,
        issuer_name=get_settings().mfa_issuer,
    )


def totp_step(secret: str, code: str) -> int | None:
    """Return the 30-second step a code belongs to, allowing ±1 step of drift."""
    cleaned = "".join(character for character in code if character.isdigit())
    if len(cleaned) != TOTP_DIGITS:
        return None
    totp = pyotp.TOTP(secret, digits=TOTP_DIGITS, interval=TOTP_STEP_SECONDS)
    current = int(time.time()) // TOTP_STEP_SECONDS
    for offset in range(-TOTP_INTERVAL, TOTP_INTERVAL + 1):
        step = current + offset
        if hmac.compare_digest(totp.at(step * TOTP_STEP_SECONDS), cleaned):
            return step
    return None


def qr_svg_data_uri(uri: str) -> str:
    image = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buffer = io.BytesIO()
    image.save(buffer)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


# --------------------------------------------------------------- recovery codes


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    codes: list[str] = []
    for _ in range(count):
        raw = "".join(secrets.choice(RECOVERY_CODE_ALPHABET) for _ in range(8))
        codes.append(f"{raw[:4]}-{raw[4:]}")
    return codes


def normalize_recovery_code(code: str) -> str:
    return "".join(character for character in code.upper() if character.isalnum())


def hash_recovery_code(code: str) -> str:
    return hashlib.sha256(normalize_recovery_code(code).encode("utf-8")).hexdigest()
