//! Portal pasien (ADR-0036): login OTP WhatsApp dan sesi pasien, terpisah dari sesi staf.
//! No. RM, tanggal lahir, nomor HP, dan kode OTP tidak pernah masuk log maupun audit.

use axum::extract::State;
use axum::http::{HeaderMap, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::{Json, Router, routing::get, routing::post};
use chrono::NaiveDate;
use hmac::{Hmac, KeyInit, Mac};
use serde::{Deserialize, Serialize};
use serde_json::json;
use sha2::Sha256;
use uuid::Uuid;

use crate::AppState;
use crate::audit::{self, Actor, Entry, Outcome};
use crate::auth::{ApiError, cookie_value, session_cookie};
use crate::crypto::{hash_cookie_value, new_session_token};

pub const PATIENT_COOKIE: &str = "myitaru_patient_session";
pub const OTP_TTL_MINUTES: i32 = 5;
pub const OTP_MAX_ATTEMPTS: i16 = 5;
/// Maksimal permintaan OTP per akun dalam satu jendela (biaya WA + spam ke nomor pasien).
pub const OTP_MAX_PER_WINDOW: i64 = 3;
pub const OTP_WINDOW_MINUTES: i32 = 15;
pub const PATIENT_SESSION_HOURS: i32 = 2;
const MAX_USER_AGENT: usize = 512;

pub fn routes() -> Router<AppState> {
    Router::new()
        .route("/portal/auth/otp", post(request_otp))
        .route("/portal/auth/verify", post(verify_otp))
        .route("/portal/auth/me", get(me))
        .route("/portal/auth/logout", post(logout))
}

// ---------- error ----------

fn invalid_otp() -> ApiError {
    // Satu jawaban untuk tantangan tak dikenal, kedaluwarsa, terpakai, habis percobaan, atau kode salah.
    ApiError::new(
        StatusCode::UNAUTHORIZED,
        "INVALID_OTP",
        "Kode salah atau sudah tidak berlaku. Minta kode baru.",
    )
}

fn wa_unconfigured() -> ApiError {
    ApiError::new(
        StatusCode::SERVICE_UNAVAILABLE,
        "NOT_CONFIGURED",
        "WA Gateway belum dikonfigurasi.",
    )
}

// ---------- payload ----------

#[derive(Deserialize)]
pub struct OtpRequest {
    medical_record_no: String,
    birth_date: NaiveDate,
}

#[derive(Deserialize)]
pub struct VerifyRequest {
    challenge_id: Uuid,
    code: String,
}

#[derive(Serialize)]
pub struct PatientIdentity {
    #[serde(skip_serializing)]
    pub session_id: Uuid,
    pub account_id: Uuid,
    pub patient_id: Uuid,
}

// ---------- OTP ----------

/// 202 dengan bentuk sama baik data cocok maupun tidak (anti-enumerasi No. RM).
async fn request_otp(
    State(state): State<AppState>,
    Json(req): Json<OtpRequest>,
) -> Result<Response, ApiError> {
    let wa = state.wa_gateway.clone().ok_or_else(wa_unconfigured)?;
    let mrn = req.medical_record_no.trim();
    if mrn.len() != 8 || !mrn.bytes().all(|b| b.is_ascii_digit()) {
        return Err(ApiError::new(
            StatusCode::UNPROCESSABLE_ENTITY,
            "INVALID_REQUEST",
            "No. RM harus 8 digit.",
        ));
    }
    let challenge_id = Uuid::new_v4();
    let accepted = (
        StatusCode::ACCEPTED,
        Json(json!({
            "challenge_id": challenge_id,
            "expires_in_seconds": OTP_TTL_MINUTES * 60,
        })),
    )
        .into_response();

    let mut tx = state.pool.begin().await?;
    let account = sqlx::query!(
        "SELECT a.id, p.phone AS \"phone!\" FROM patient_accounts a \
         JOIN patients p ON p.id = a.patient_id \
         WHERE p.mrn = $1 AND p.birth_date = $2 AND a.status = 'active' \
           AND p.is_active AND p.phone IS NOT NULL \
         FOR UPDATE OF a",
        mrn,
        req.birth_date
    )
    .fetch_optional(&mut *tx)
    .await?;
    let Some(account) = account else {
        audit_denied(&mut tx, None, "portal.otp.request", "no_match").await?;
        tx.commit().await?;
        return Ok(accepted);
    };

    // Kunci baris akun di atas membuat hitungan ini aman terhadap permintaan paralel.
    let recent = sqlx::query_scalar!(
        "SELECT count(*) AS \"n!\" FROM patient_otp_challenges \
         WHERE account_id = $1 AND created_at > now() - make_interval(mins => $2)",
        account.id,
        OTP_WINDOW_MINUTES
    )
    .fetch_one(&mut *tx)
    .await?;
    if recent >= OTP_MAX_PER_WINDOW {
        audit_denied(
            &mut tx,
            Some(account.id),
            "portal.otp.request",
            "rate_limited",
        )
        .await?;
        tx.commit().await?;
        return Ok(accepted);
    }

    let code = new_otp_code();
    // Hanya satu kode aktif per akun: kode lama gugur saat kode baru diminta.
    sqlx::query!(
        "UPDATE patient_otp_challenges SET consumed_at = now() \
         WHERE account_id = $1 AND consumed_at IS NULL",
        account.id
    )
    .execute(&mut *tx)
    .await?;
    sqlx::query!(
        "INSERT INTO patient_otp_challenges (id, account_id, code_hash, expires_at) \
         VALUES ($1, $2, $3, now() + make_interval(mins => $4))",
        challenge_id,
        account.id,
        &otp_hash(&state.session_secret, challenge_id, &code)[..],
        OTP_TTL_MINUTES
    )
    .execute(&mut *tx)
    .await?;
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Patient(Some(account.id)),
            session_id: None,
            action: "portal.otp.request",
            resource: None,
            outcome: Outcome::Success,
            details: json!({}),
        },
    )
    .await?;
    // Commit sebelum kirim: kuota terpakai walau WA gagal, agar kegagalan tidak bisa dipakai membanjiri.
    tx.commit().await?;

    if let Err(err) = send_otp(&state, &wa, &account.phone, challenge_id, &code).await {
        sqlx::query!(
            "UPDATE patient_otp_challenges SET consumed_at = now() WHERE id = $1",
            challenge_id
        )
        .execute(&state.pool)
        .await?;
        return Err(err);
    }
    Ok(accepted)
}

async fn send_otp(
    state: &AppState,
    wa: &crate::config::WaGatewayConfig,
    phone: &str,
    challenge_id: Uuid,
    code: &str,
) -> Result<(), ApiError> {
    let body = json!({
        "recipient": phone,
        "message": format!(
            "Kode masuk Portal Pasien: {code}. Berlaku {OTP_TTL_MINUTES} menit. \
             Jangan berikan kode ini kepada siapa pun, termasuk petugas."
        ),
        "idempotency_key": challenge_id,
    });
    let response = state
        .http
        .post(format!("{}/api/v1/messages", wa.url))
        .bearer_auth(wa.token())
        .header(header::CONTENT_TYPE, "application/json")
        .header(header::ACCEPT, "application/json")
        .body(body.to_string())
        .send()
        .await
        .map_err(|_| {
            tracing::warn!("WA gateway tidak dapat dihubungi");
            ApiError::new(
                StatusCode::BAD_GATEWAY,
                "WA_GATEWAY_UNAVAILABLE",
                "WA Gateway tidak dapat dihubungi.",
            )
        })?;
    match response.status().as_u16() {
        200 | 202 => Ok(()),
        503 => Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "NOT_CONFIGURED",
            "WhatsApp sidecar belum dikonfigurasi.",
        )),
        status => {
            // Body upstream tidak dibaca/di-log: bisa memuat nomor tujuan.
            tracing::warn!(status, "WA gateway menolak pengiriman OTP");
            Err(ApiError::new(
                StatusCode::BAD_GATEWAY,
                "WA_GATEWAY_REJECTED",
                "WA Gateway menolak pengiriman kode.",
            ))
        }
    }
}

async fn verify_otp(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): Json<VerifyRequest>,
) -> Result<Response, ApiError> {
    let mut tx = state.pool.begin().await?;
    let challenge = sqlx::query!(
        "SELECT c.account_id, a.patient_id, c.code_hash, c.attempts, \
                (c.consumed_at IS NULL AND c.expires_at > now()) AS \"live!\" \
         FROM patient_otp_challenges c \
         JOIN patient_accounts a ON a.id = c.account_id \
         JOIN patients p ON p.id = a.patient_id \
         WHERE c.id = $1 AND a.status = 'active' AND p.is_active \
         FOR UPDATE OF c",
        req.challenge_id
    )
    .fetch_optional(&mut *tx)
    .await?;
    let Some(c) = challenge else {
        audit_denied(&mut tx, None, "portal.login.failure", "unknown_challenge").await?;
        tx.commit().await?;
        return Err(invalid_otp());
    };
    if !c.live || c.attempts >= OTP_MAX_ATTEMPTS {
        audit_denied(
            &mut tx,
            Some(c.account_id),
            "portal.login.failure",
            "expired",
        )
        .await?;
        tx.commit().await?;
        return Err(invalid_otp());
    }
    if !otp_matches(
        &state.session_secret,
        req.challenge_id,
        &req.code,
        &c.code_hash,
    ) {
        // Percobaan terakhir menggugurkan tantangan.
        sqlx::query!(
            "UPDATE patient_otp_challenges SET attempts = attempts + 1, \
               consumed_at = CASE WHEN attempts + 1 >= $2 THEN now() END \
             WHERE id = $1",
            req.challenge_id,
            i32::from(OTP_MAX_ATTEMPTS)
        )
        .execute(&mut *tx)
        .await?;
        audit_denied(
            &mut tx,
            Some(c.account_id),
            "portal.login.failure",
            "bad_code",
        )
        .await?;
        tx.commit().await?;
        return Err(invalid_otp());
    }

    sqlx::query!(
        "UPDATE patient_otp_challenges SET consumed_at = now() WHERE id = $1",
        req.challenge_id
    )
    .execute(&mut *tx)
    .await?;
    let token = new_session_token(&state.session_secret);
    let user_agent = headers
        .get(header::USER_AGENT)
        .and_then(|v| v.to_str().ok())
        .map(|s| s.chars().take(MAX_USER_AGENT).collect::<String>());
    let session_id = sqlx::query_scalar!(
        "INSERT INTO patient_sessions (account_id, token_hash, expires_at, user_agent) \
         VALUES ($1, $2, now() + make_interval(hours => $3), $4) RETURNING id",
        c.account_id,
        &token.hash[..],
        PATIENT_SESSION_HOURS,
        user_agent
    )
    .fetch_one(&mut *tx)
    .await?;
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Patient(Some(c.account_id)),
            session_id: Some(session_id),
            action: "portal.login.success",
            resource: None,
            outcome: Outcome::Success,
            details: json!({}),
        },
    )
    .await?;
    tx.commit().await?;

    let patient = PatientIdentity {
        session_id,
        account_id: c.account_id,
        patient_id: c.patient_id,
    };
    let cookie = session_cookie(
        PATIENT_COOKIE,
        &token.cookie_value,
        i64::from(PATIENT_SESSION_HOURS) * 3600,
    );
    Ok((
        [(header::SET_COOKIE, cookie)],
        Json(json!({ "patient": patient })),
    )
        .into_response())
}

async fn audit_denied(
    tx: &mut sqlx::PgConnection,
    account_id: Option<Uuid>,
    action: &'static str,
    reason: &'static str,
) -> Result<(), ApiError> {
    audit::record(
        tx,
        Entry {
            actor: Actor::Patient(account_id),
            session_id: None,
            action,
            resource: None,
            outcome: Outcome::Denied,
            details: json!({ "reason": reason }),
        },
    )
    .await?;
    Ok(())
}

// ---------- sesi ----------

/// Identitas pasien dari cookie sesi portal yang masih aktif; cookie staf tidak pernah diterima.
pub async fn authenticate_patient(
    state: &AppState,
    headers: &HeaderMap,
) -> Result<PatientIdentity, ApiError> {
    let hash = patient_session_hash(state, headers).ok_or_else(ApiError::unauthenticated)?;
    let identity = sqlx::query_as!(
        PatientIdentity,
        "UPDATE patient_sessions s SET last_seen_at = now() \
         FROM patient_accounts a JOIN patients p ON p.id = a.patient_id \
         WHERE s.account_id = a.id AND s.token_hash = $1 AND s.revoked_at IS NULL \
           AND s.expires_at > now() AND a.status = 'active' AND p.is_active \
         RETURNING s.id AS session_id, a.id AS account_id, a.patient_id",
        &hash[..]
    )
    .fetch_optional(&state.pool)
    .await?;
    identity.ok_or_else(ApiError::unauthenticated)
}

async fn me(State(state): State<AppState>, headers: HeaderMap) -> Result<Response, ApiError> {
    let patient = authenticate_patient(&state, &headers).await?;
    Ok(Json(json!({ "patient": patient })).into_response())
}

async fn logout(State(state): State<AppState>, headers: HeaderMap) -> Result<Response, ApiError> {
    if let Some(hash) = patient_session_hash(&state, &headers) {
        let mut tx = state.pool.begin().await?;
        let revoked = sqlx::query!(
            "UPDATE patient_sessions SET revoked_at = now() \
             WHERE token_hash = $1 AND revoked_at IS NULL RETURNING id, account_id",
            &hash[..]
        )
        .fetch_optional(&mut *tx)
        .await?;
        if let Some(r) = revoked {
            audit::record(
                &mut *tx,
                Entry {
                    actor: Actor::Patient(Some(r.account_id)),
                    session_id: Some(r.id),
                    action: "portal.logout",
                    resource: None,
                    outcome: Outcome::Success,
                    details: json!({}),
                },
            )
            .await?;
        }
        tx.commit().await?;
    }
    Ok((
        StatusCode::NO_CONTENT,
        [(header::SET_COOKIE, session_cookie(PATIENT_COOKIE, "", 0))],
    )
        .into_response())
}

fn patient_session_hash(state: &AppState, headers: &HeaderMap) -> Option<[u8; 32]> {
    hash_cookie_value(
        &state.session_secret,
        cookie_value(headers, PATIENT_COOKIE)?,
    )
}

// ---------- kripto OTP ----------

/// 6 digit seragam (rejection sampling, tanpa bias modulo).
fn new_otp_code() -> String {
    const LIMIT: u32 = u32::MAX - (u32::MAX % 1_000_000);
    loop {
        let mut b = [0u8; 4];
        rand::fill(&mut b[..]);
        let n = u32::from_le_bytes(b);
        if n < LIMIT {
            return format!("{:06}", n % 1_000_000);
        }
    }
}

fn otp_mac(secret: &[u8], challenge_id: Uuid, code: &str) -> Hmac<Sha256> {
    let mut mac = Hmac::<Sha256>::new_from_slice(secret).expect("HMAC menerima kunci berapa pun");
    mac.update(b"portal-otp:");
    mac.update(challenge_id.as_bytes());
    mac.update(code.as_bytes());
    mac
}

/// HMAC terikat ID tantangan: hash yang bocor tidak bisa dipakai ulang di tantangan lain.
fn otp_hash(secret: &[u8], challenge_id: Uuid, code: &str) -> [u8; 32] {
    otp_mac(secret, challenge_id, code)
        .finalize()
        .into_bytes()
        .into()
}

fn otp_matches(secret: &[u8], challenge_id: Uuid, code: &str, stored: &[u8]) -> bool {
    code.len() == 6
        && code.bytes().all(|b| b.is_ascii_digit())
        && otp_mac(secret, challenge_id, code)
            .verify_slice(stored)
            .is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn otp_code_is_six_digits() {
        for _ in 0..200 {
            let c = new_otp_code();
            assert_eq!(c.len(), 6);
            assert!(c.bytes().all(|b| b.is_ascii_digit()));
        }
    }

    #[test]
    fn otp_hash_bound_to_secret_challenge_and_code() {
        let (s, id) = ([7u8; 32], Uuid::new_v4());
        let h = otp_hash(&s, id, "123456");
        assert!(otp_matches(&s, id, "123456", &h));
        assert!(!otp_matches(&s, id, "123457", &h));
        assert!(!otp_matches(&s, Uuid::new_v4(), "123456", &h));
        assert!(!otp_matches(&[8u8; 32], id, "123456", &h));
        assert!(!otp_matches(&s, id, "12345", &h));
        assert!(!otp_matches(&s, id, "12345a", &h));
    }
}
