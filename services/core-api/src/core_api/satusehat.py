"""SATUSEHAT: klien FHIR, enqueue saat kunjungan selesai, dan prosesor antrean (ADR-0016).

Zero-PHI: galat dan log hanya berisi kode/status HTTP; isi respons upstream tidak disimpan.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import Connection, Engine, text

from core_api.config import Settings

log = logging.getLogger(__name__)

BASE_URLS = {
    "staging": "https://api-satusehat-stg.dto.kemkes.go.id",
    "production": "https://api-satusehat.kemkes.go.id",
}
NIK_SYSTEM = "https://fhir.kemkes.go.id/id/nik"
IHS_SYSTEM = "https://fhir.kemkes.go.id/id/ihs-number"
TIMEOUT_S = 15.0
MAX_ATTEMPTS = 10
MAX_BACKOFF = timedelta(hours=6)
PREREQ_RETRY = timedelta(hours=1)
WAIT_ENCOUNTER_RETRY = timedelta(minutes=10)

ENCOUNTER_CLASS = {
    "AMB": "ambulatory",
    "EMER": "emergency",
    "IMP": "inpatient encounter",
}


class SatusehatError(Exception):
    """Galat upstream. `code` aman dicatat (tanpa isi respons)."""

    def __init__(self, code: str, http_status: int | None, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status
        self.retryable = retryable


class PrerequisiteMissing(Exception):
    def __init__(self, code: str, retry_after: timedelta = PREREQ_RETRY) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


class LocalRecordMissing(Exception):
    """Baris lokal yang dirujuk antrean sudah tidak ada; tidak bisa dikirim ulang."""


def _classify(status: int) -> SatusehatError:
    retryable = status in (401, 408, 429) or status >= 500
    return SatusehatError(f"HTTP_{status}", status, retryable)


class SatusehatClient:
    """Klien OAuth2 client-credentials + FHIR R4. Wajib `settings.satusehat_configured`."""

    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        if not settings.satusehat_configured:
            raise ValueError("SATUSEHAT belum dikonfigurasi")
        self._settings = settings
        self._base = BASE_URLS[settings.satusehat_env]
        self._http = http or httpx.Client(timeout=TIMEOUT_S)
        self._token: str | None = None
        self._token_expires = 0.0

    def __repr__(self) -> str:
        return f"SatusehatClient(env={self._settings.satusehat_env!r})"

    @property
    def org_id(self) -> str:
        return self._settings.satusehat_org_id

    def _access_token(self) -> str:
        if self._token and self._token_expires > time.monotonic() + 30:
            return self._token
        try:
            resp = self._http.post(
                f"{self._base}/oauth2/v1/accesstoken",
                params={"grant_type": "client_credentials"},
                data={
                    "client_id": self._settings.satusehat_client_id,
                    "client_secret": self._settings.satusehat_client_secret,
                },
            )
        except httpx.HTTPError as exc:
            raise SatusehatError("AUTH_UNAVAILABLE", None, True) from exc
        if resp.status_code != 200:
            self._token = None
            err = _classify(resp.status_code)
            raise SatusehatError(f"AUTH_{err.code}", resp.status_code, err.retryable)
        try:
            payload = resp.json()
            token = payload["access_token"]
            expires_in = int(payload["expires_in"])
        except (ValueError, KeyError, TypeError) as exc:
            raise SatusehatError("AUTH_INVALID_RESPONSE", resp.status_code, True) from exc
        if not isinstance(token, str) or not token or expires_in <= 0:
            raise SatusehatError("AUTH_INVALID_RESPONSE", resp.status_code, True)
        self._token = token
        self._token_expires = time.monotonic() + max(30, expires_in - 30)
        return token

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._access_token()}",
            "Accept": "application/fhir+json, application/json",
        }
        try:
            resp = self._http.request(
                method, f"{self._base}/fhir-r4/v1/{path}", headers=headers, **kwargs
            )
        except httpx.HTTPError as exc:
            raise SatusehatError("UNAVAILABLE", None, True) from exc
        if resp.status_code == 401:
            self._token = None
        if resp.status_code >= 300:
            raise _classify(resp.status_code)
        try:
            body = resp.json()
        except ValueError as exc:
            raise SatusehatError("INVALID_RESPONSE", resp.status_code, True) from exc
        if not isinstance(body, dict):
            raise SatusehatError("INVALID_RESPONSE", resp.status_code, True)
        return body

    def create(self, resource: dict[str, Any]) -> str:
        """POST resource; kembalikan id FHIR yang diberikan server."""
        body = self._request("POST", resource["resourceType"], json=resource)
        fhir_id = body.get("id")
        if not isinstance(fhir_id, str) or not fhir_id or len(fhir_id) > 64:
            raise SatusehatError("INVALID_RESPONSE", 201, True)
        return fhir_id

    def find_patient_ihs(self, nik: str) -> list[str]:
        body = self._request("GET", "Patient", params={"identifier": f"{NIK_SYSTEM}|{nik}"})
        found: list[str] = []
        for entry in body.get("entry") or []:
            resource = entry.get("resource") if isinstance(entry, dict) else None
            if isinstance(resource, dict) and isinstance(resource.get("id"), str):
                found.append(resource["id"])
        return found


# --- enqueue ---------------------------------------------------------------------------------


def enqueue_encounter(conn: Connection, encounter_id: uuid.UUID) -> None:
    """Dipanggil di transaksi yang sama saat kunjungan `finished`. Idempoten."""
    conn.execute(
        text(
            "INSERT INTO fhir_sync_queue (encounter_id, resource_type, local_id) "
            "VALUES (:e, 'Encounter', :e) "
            "ON CONFLICT (resource_type, local_id) DO NOTHING"
        ),
        {"e": encounter_id},
    )
    conn.execute(
        text(
            "INSERT INTO fhir_sync_queue (encounter_id, resource_type, local_id) "
            "SELECT encounter_id, 'Condition', id FROM diagnoses_icd10 WHERE encounter_id = :e "
            "ON CONFLICT (resource_type, local_id) DO NOTHING"
        ),
        {"e": encounter_id},
    )


# --- payload builder ---------------------------------------------------------------------------


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _period(start: datetime, end: datetime | None) -> dict[str, str]:
    period = {"start": _iso(start)}
    if end is not None:
        period["end"] = _iso(end)
    return period


def build_encounter(conn: Connection, encounter_id: uuid.UUID, org_id: str) -> dict[str, Any]:
    row = (
        conn.execute(
            text(
                "SELECT e.encounter_class, e.status, e.started_at, e.in_progress_at, e.ended_at, "
                "pm.ihs_number AS patient_ihs, dm.ihs_number AS practitioner_ihs, "
                "c.satusehat_location_id AS location_id "
                "FROM encounters e "
                "LEFT JOIN ihs_patient_mappings pm ON pm.patient_id = e.patient_id "
                "LEFT JOIN ihs_practitioner_mappings dm ON dm.staff_user_id = e.practitioner_id "
                "LEFT JOIN clinics c ON c.id = e.clinic_id "
                "WHERE e.id = :id"
            ),
            {"id": encounter_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise LocalRecordMissing
    if row["status"] != "finished" or row["ended_at"] is None:
        raise PrerequisiteMissing("ENCOUNTER_NOT_FINISHED")
    if row["patient_ihs"] is None:
        raise PrerequisiteMissing("MAPPING_PATIENT_MISSING")
    if row["practitioner_ihs"] is None:
        raise PrerequisiteMissing("MAPPING_PRACTITIONER_MISSING")
    if row["location_id"] is None:
        raise PrerequisiteMissing("LOCATION_MISSING")

    started, in_progress, ended = row["started_at"], row["in_progress_at"], row["ended_at"]
    history = [{"status": "arrived", "period": _period(started, in_progress or ended)}]
    if in_progress is not None:
        history.append({"status": "in-progress", "period": _period(in_progress, ended)})
    history.append({"status": "finished", "period": _period(ended, ended)})
    cls = row["encounter_class"]
    return {
        "resourceType": "Encounter",
        "identifier": [
            {
                "system": f"http://sys-ids.kemkes.go.id/encounter/{org_id}",
                "value": str(encounter_id),
            }
        ],
        "status": "finished",
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": cls,
            "display": ENCOUNTER_CLASS[cls],
        },
        "subject": {"reference": f"Patient/{row['patient_ihs']}"},
        "participant": [
            {
                "type": [
                    {
                        "coding": [
                            {
                                "system": "http://terminology.hl7.org/CodeSystem/v3-ParticipationType",
                                "code": "ATND",
                                "display": "attender",
                            }
                        ]
                    }
                ],
                "individual": {"reference": f"Practitioner/{row['practitioner_ihs']}"},
            }
        ],
        "period": _period(started, ended),
        "location": [{"location": {"reference": f"Location/{row['location_id']}"}}],
        "statusHistory": history,
        "serviceProvider": {"reference": f"Organization/{org_id}"},
    }


def build_condition(conn: Connection, diagnosis_id: uuid.UUID) -> dict[str, Any]:
    row = (
        conn.execute(
            text(
                "SELECT d.icd10_code, i.display, pm.ihs_number AS patient_ihs, "
                "q.fhir_id AS encounter_fhir_id "
                "FROM diagnoses_icd10 d "
                "JOIN encounters e ON e.id = d.encounter_id "
                "JOIN icd10_codes i ON i.code = d.icd10_code "
                "LEFT JOIN ihs_patient_mappings pm ON pm.patient_id = e.patient_id "
                "LEFT JOIN fhir_sync_queue q ON q.resource_type = 'Encounter' "
                "AND q.local_id = d.encounter_id AND q.status = 'sent' "
                "WHERE d.id = :id"
            ),
            {"id": diagnosis_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise LocalRecordMissing
    if row["encounter_fhir_id"] is None:
        raise PrerequisiteMissing("ENCOUNTER_NOT_SENT", WAIT_ENCOUNTER_RETRY)
    if row["patient_ihs"] is None:
        raise PrerequisiteMissing("MAPPING_PATIENT_MISSING")
    return {
        "resourceType": "Condition",
        "clinicalStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                    "code": "active",
                    "display": "Active",
                }
            ]
        },
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/condition-category",
                        "code": "encounter-diagnosis",
                        "display": "Encounter Diagnosis",
                    }
                ]
            }
        ],
        "code": {
            "coding": [
                {
                    "system": "http://hl7.org/fhir/sid/icd-10",
                    "code": row["icd10_code"],
                    "display": row["display"],
                }
            ]
        },
        "subject": {"reference": f"Patient/{row['patient_ihs']}"},
        "encounter": {"reference": f"Encounter/{row['encounter_fhir_id']}"},
    }


# --- prosesor antrean --------------------------------------------------------------------------


@dataclass
class RunResult:
    sent: int = 0
    retry: int = 0
    dead: int = 0
    skipped: int = 0


def backoff(attempts: int) -> timedelta:
    return min(timedelta(minutes=2 ** min(attempts, 20)), MAX_BACKOFF)


def _log(conn: Connection, queue_id: uuid.UUID, outcome: str, http: int | None, code: str | None):
    conn.execute(
        text(
            "INSERT INTO fhir_transaction_logs (queue_id, outcome, http_status, error_code) "
            "VALUES (:q, :o, :h, :c)"
        ),
        {"q": queue_id, "o": outcome, "h": http, "c": code},
    )


def process_one(conn: Connection, client: SatusehatClient, result: RunResult) -> bool:
    row = (
        conn.execute(
            text(
                "SELECT id, resource_type, local_id, attempts FROM fhir_sync_queue "
                "WHERE status = 'pending' AND next_attempt_at <= now() "
                "ORDER BY (resource_type = 'Condition'), next_attempt_at "
                "LIMIT 1 FOR UPDATE SKIP LOCKED"
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return False
    qid = row["id"]
    try:
        if row["resource_type"] == "Encounter":
            resource = build_encounter(conn, row["local_id"], client.org_id)
        else:
            resource = build_condition(conn, row["local_id"])
    except LocalRecordMissing:
        conn.execute(
            text(
                "UPDATE fhir_sync_queue SET status = 'dead', last_error_code = :c, "
                "updated_at = now() WHERE id = :id"
            ),
            {"c": "LOCAL_RECORD_MISSING", "id": qid},
        )
        _log(conn, qid, "dead", None, "LOCAL_RECORD_MISSING")
        result.dead += 1
        return True
    except PrerequisiteMissing as miss:
        conn.execute(
            text(
                "UPDATE fhir_sync_queue SET next_attempt_at = now() + :d, last_error_code = :c, "
                "updated_at = now() WHERE id = :id"
            ),
            {"d": miss.retry_after, "c": miss.code, "id": qid},
        )
        _log(conn, qid, "skipped", None, miss.code)
        result.skipped += 1
        return True

    try:
        fhir_id = client.create(resource)
    except SatusehatError as err:
        attempts = row["attempts"] + 1
        dead = not err.retryable or attempts >= MAX_ATTEMPTS
        conn.execute(
            text(
                "UPDATE fhir_sync_queue SET attempts = :a, last_error_code = :c, "
                "status = CASE WHEN :dead THEN 'dead' ELSE 'pending' END, "
                "next_attempt_at = now() + :d, updated_at = now() WHERE id = :id"
            ),
            {"a": attempts, "c": err.code, "dead": dead, "d": backoff(attempts), "id": qid},
        )
        _log(conn, qid, "dead" if dead else "retry", err.http_status, err.code)
        if dead:
            result.dead += 1
        else:
            result.retry += 1
        log.warning("satusehat kirim gagal queue=%s kode=%s", qid, err.code)
        return True

    conn.execute(
        text(
            "UPDATE fhir_sync_queue SET status = 'sent', fhir_id = :f, sent_at = now(), "
            "attempts = attempts + 1, last_error_code = NULL, updated_at = now() WHERE id = :id"
        ),
        {"f": fhir_id, "id": qid},
    )
    _log(conn, qid, "sent", 201, None)
    result.sent += 1
    return True


def process_due(engine: Engine, client: SatusehatClient, limit: int = 100) -> RunResult:
    """Proses baris jatuh tempo; satu transaksi per baris agar kegagalan tidak saling menyeret."""
    result = RunResult()
    for _ in range(limit):
        with engine.begin() as conn:
            if not process_one(conn, client, result):
                break
    return result
