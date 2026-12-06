"""Enkripsi NIK (ADR-0012): AES-256-GCM + blind index HMAC-SHA256. Gagal tertutup tanpa kunci.

Nilai NIK tidak pernah masuk pesan exception atau log.
"""

import base64
import binascii
import hashlib
import hmac
import os
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core_api.config import Settings

KEY_VERSION = 1
NIK_AAD = b"patients.nik"
_NIK_RX = re.compile(r"^[0-9]{16}$")


class PhiKeyError(Exception):
    """Kunci PHI kosong atau tidak valid."""


class InvalidNik(ValueError):
    def __init__(self) -> None:
        super().__init__("NIK harus 16 digit")


class DecryptionFailed(Exception):
    def __init__(self) -> None:
        super().__init__("ciphertext PHI tidak valid atau kunci salah")


def _decode_key(name: str, value: str) -> bytes:
    if not value:
        raise PhiKeyError(f"{name} belum diisi")
    try:
        key = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise PhiKeyError(f"{name} bukan base64 valid") from None
    if len(key) != 32:
        raise PhiKeyError(f"{name} harus 32 byte")
    return key


def normalize_nik(nik: str) -> str:
    v = nik.strip()
    if not _NIK_RX.match(v):
        raise InvalidNik
    return v


class NikCipher:
    def __init__(self, encryption_key: str, blind_index_key: str) -> None:
        enc = _decode_key("PHI_ENCRYPTION_KEY", encryption_key)
        idx = _decode_key("PHI_BLIND_INDEX_KEY", blind_index_key)
        if hmac.compare_digest(enc, idx):
            raise PhiKeyError("PHI_ENCRYPTION_KEY dan PHI_BLIND_INDEX_KEY harus berbeda")
        self._aead = AESGCM(enc)
        self._index_key = idx

    @classmethod
    def from_settings(cls, settings: Settings) -> "NikCipher":
        return cls(
            settings.phi_encryption_key.get_secret_value(),
            settings.phi_blind_index_key.get_secret_value(),
        )

    def __repr__(self) -> str:
        return "NikCipher([REDACTED])"

    def encrypt(self, nik: str) -> bytes:
        nonce = os.urandom(12)
        ct = self._aead.encrypt(nonce, normalize_nik(nik).encode(), NIK_AAD)
        return bytes([KEY_VERSION]) + nonce + ct

    def decrypt(self, blob: bytes) -> str:
        if len(blob) < 1 + 12 + 16 or blob[0] != KEY_VERSION:
            raise DecryptionFailed
        try:
            return self._aead.decrypt(blob[1:13], blob[13:], NIK_AAD).decode()
        except InvalidTag:
            raise DecryptionFailed from None

    def blind_index(self, nik: str) -> bytes:
        return hmac.new(self._index_key, normalize_nik(nik).encode(), hashlib.sha256).digest()
