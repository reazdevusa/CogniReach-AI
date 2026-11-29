"""AES-256-GCM encryption vault for tenant secrets.

Layout of `ciphertext` column: 12-byte nonce || AES-GCM ciphertext (tag appended).
Key hierarchy: a single master key (env VAULT_MASTER_KEY) is stretched per-tenant
with HKDF-SHA256(tenant_id) so ciphertexts are non-portable across tenants.
"""
from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings


class VaultError(Exception):
    pass


def _master_key() -> bytes:
    raw = settings.vault_master_key
    if not raw:
        if settings.app_env == "development":
            raw = base64.urlsafe_b64encode(b"dev-only-vault-key-do-not-ship!"[:32].ljust(32, b"0")).decode()
        else:
            raise VaultError("VAULT_MASTER_KEY is not configured")
    try:
        key = base64.urlsafe_b64decode(raw)
    except Exception as exc:
        raise VaultError("VAULT_MASTER_KEY must be urlsafe base64") from exc
    if len(key) < 32:
        key = key.ljust(32, b"\x00")
    return key[:32]


def _tenant_key(tenant_id: str) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=f"cognireach-vault:{tenant_id}".encode(),
    ).derive(_master_key())


def encrypt(tenant_id: str, plaintext: str) -> bytes:
    nonce = os.urandom(12)
    aes = AESGCM(_tenant_key(tenant_id))
    return nonce + aes.encrypt(nonce, plaintext.encode(), associated_data=tenant_id.encode())


def decrypt(tenant_id: str, blob: bytes) -> str:
    nonce, ct = blob[:12], blob[12:]
    aes = AESGCM(_tenant_key(tenant_id))
    try:
        return aes.decrypt(nonce, ct, associated_data=tenant_id.encode()).decode()
    except InvalidTag as exc:
        raise VaultError("Decryption failed — wrong tenant or corrupted blob") from exc
