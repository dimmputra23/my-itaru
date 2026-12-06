"""Enkripsi NIK (ADR-0012)."""

import base64

import pytest

from core_api.config import Settings
from core_api.phi import DecryptionFailed, InvalidNik, NikCipher, PhiKeyError

K1 = base64.b64encode(b"\x01" * 32).decode()
K2 = base64.b64encode(b"\x02" * 32).decode()
NIK = "3578010101900001"


def test_roundtrip_and_random_nonce() -> None:
    c = NikCipher(K1, K2)
    a, b = c.encrypt(NIK), c.encrypt(f" {NIK} ")
    assert a != b
    assert len(a) == 45 and a[0] == 1
    assert NIK.encode() not in a
    assert c.decrypt(a) == c.decrypt(b) == NIK


def test_blind_index_deterministic_and_keyed() -> None:
    c = NikCipher(K1, K2)
    assert c.blind_index(NIK) == c.blind_index(f"{NIK}\n")
    assert len(c.blind_index(NIK)) == 32
    other = NikCipher(K1, base64.b64encode(b"\x03" * 32).decode())
    assert other.blind_index(NIK) != c.blind_index(NIK)


def test_tamper_and_wrong_key_rejected() -> None:
    c = NikCipher(K1, K2)
    blob = bytearray(c.encrypt(NIK))
    blob[-1] ^= 1
    with pytest.raises(DecryptionFailed):
        c.decrypt(bytes(blob))
    wrong = NikCipher(base64.b64encode(b"\x09" * 32).decode(), K2)
    with pytest.raises(DecryptionFailed):
        wrong.decrypt(c.encrypt(NIK))
    with pytest.raises(DecryptionFailed):
        c.decrypt(b"\x02" + c.encrypt(NIK)[1:])  # versi kunci tak dikenal


@pytest.mark.parametrize("bad", ["", "123", "35780101019000011", "357801010190000a"])
def test_invalid_nik_rejected_without_echo(bad: str) -> None:
    c = NikCipher(K1, K2)
    with pytest.raises(InvalidNik) as exc:
        c.encrypt(bad)
    assert bad not in str(exc.value) or bad == ""


@pytest.mark.parametrize(
    ("enc", "idx", "msg"),
    [
        ("", K2, "PHI_ENCRYPTION_KEY belum diisi"),
        (K1, "", "PHI_BLIND_INDEX_KEY belum diisi"),
        ("bukan base64!", K2, "PHI_ENCRYPTION_KEY bukan base64 valid"),
        (base64.b64encode(b"x" * 16).decode(), K2, "PHI_ENCRYPTION_KEY harus 32 byte"),
        (K1, K1, "harus berbeda"),
    ],
)
def test_keys_fail_closed(enc: str, idx: str, msg: str) -> None:
    with pytest.raises(PhiKeyError, match=msg):
        NikCipher(enc, idx)


def test_settings_keys_are_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PHI_ENCRYPTION_KEY", K1)
    monkeypatch.setenv("PHI_BLIND_INDEX_KEY", K2)
    s = Settings()
    assert K1 not in repr(s) and K2 not in repr(s)
    c = NikCipher.from_settings(s)
    assert "REDACTED" in repr(c)
    assert c.decrypt(c.encrypt(NIK)) == NIK


def test_unconfigured_settings_fail_closed() -> None:
    with pytest.raises(PhiKeyError):
        NikCipher.from_settings(Settings())
