"""Konfigurasi dari env. Kredensial kosong = integrasi belum dikonfigurasi (503), tanpa mock."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""

    # ADR-0034: masa simpan audit (hari) diputuskan owner; kosong = job retensi menolak jalan.
    audit_retention_days: int | None = Field(default=None, ge=1)
    # Login pemilik audit (bukan runtime) untuk job retensi.
    audit_retention_database_url: str = ""

    satusehat_env: Literal["staging", "production"] = "staging"
    satusehat_client_id: str = ""
    satusehat_client_secret: str = ""
    satusehat_org_id: str = ""

    bpjs_vclaim_base_url: str = ""
    bpjs_cons_id: str = ""
    bpjs_secret_key: str = ""
    bpjs_user_key: str = ""

    gemini_api_key: str = ""

    # ADR-0024: URL dasar server video (mis. Jitsi self-hosted). Kosong = video telemedicine 503.
    telemed_video_base_url: str = ""

    # ADR-0030: Laravel WA Gateway; empty URL/token fails closed.
    wa_gateway_url: str = ""
    wa_gateway_token: SecretStr = SecretStr("")

    # ADR-0012: base64 32 byte, dua kunci berbeda. Kosong = operasi NIK gagal tertutup.
    phi_encryption_key: SecretStr = SecretStr("")
    phi_blind_index_key: SecretStr = SecretStr("")

    # ADR-0013: sama dengan security-edge, minimal 32 byte. Kosong = endpoint ber-auth 503.
    internal_auth_secret: SecretStr = SecretStr("")

    # ADR-0017: zona tanggal kerja presensi, nama IANA (WIB/WITA/WIT).
    facility_timezone: str = "Asia/Jakarta"

    @field_validator("audit_retention_days", mode="before")
    @classmethod
    def _blank_is_undecided(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("facility_timezone")
    @classmethod
    def _valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("FACILITY_TIMEZONE bukan nama zona IANA") from exc
        return value

    @property
    def satusehat_configured(self) -> bool:
        return all((self.satusehat_client_id, self.satusehat_client_secret, self.satusehat_org_id))

    @property
    def bpjs_vclaim_configured(self) -> bool:
        return all(
            (self.bpjs_vclaim_base_url, self.bpjs_cons_id, self.bpjs_secret_key, self.bpjs_user_key)
        )

    @property
    def telemed_video_configured(self) -> bool:
        return self.telemed_video_base_url.startswith("https://")

    @property
    def wa_gateway_configured(self) -> bool:
        try:
            parsed = urlsplit(self.wa_gateway_url)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError:
            return False
        local_http = parsed.scheme == "http" and hostname in {"localhost", "127.0.0.1"}
        return bool(
            hostname
            and (parsed.scheme == "https" or local_http)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
            and not parsed.query
            and (port is None or 1 <= port <= 65535)
            and self.wa_gateway_token.get_secret_value()
        )

    @property
    def ai_configured(self) -> bool:
        return bool(self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
