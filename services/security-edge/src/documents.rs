//! Registry dokumen ber-QR dan tanda tangan Ed25519 (ADR-0010-b).
//!
//! Token QR = base64url(document_id ‖ signature). Tanda tangan meliputi
//! `CONTEXT ‖ key_id ‖ document_id ‖ content_sha256`; panjang document_id dan hash tetap,
//! jadi gabungannya tidak ambigu. QR dan halaman publik tidak memuat PHI.

use std::collections::HashMap;

use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::{Json, Router, routing::get, routing::post};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use chrono::{DateTime, Utc};
use ed25519_dalek::{Signature, Signer as _, SigningKey, VerifyingKey};
use serde::Deserialize;
use serde_json::json;
use uuid::Uuid;

use crate::AppState;
use crate::audit::{self, Actor, Entry, Outcome};
use crate::auth::ApiError;
use crate::config::QrConfig;
use crate::rbac::CurrentUser;

pub const ISSUE: &str = "document.issue";
pub const REVOKE: &str = "document.revoke";
pub const VERIFY_URL_BASE: &str = "https://myitaru.my.id/v/";
const CONTEXT: &[u8] = b"myitaru-doc-v1\0";
const TOKEN_BYTES: usize = 16 + 64;
const MAX_REASON_CHARS: usize = 500;

pub struct DocSigner {
    key_id: String,
    signing: SigningKey,
    verifying: HashMap<String, VerifyingKey>,
    facility_name: String,
}

impl DocSigner {
    pub fn new(qr: &QrConfig) -> Result<Self, &'static str> {
        let signing = SigningKey::from_bytes(qr.seed());
        let mut verifying = HashMap::from([(qr.key_id.clone(), signing.verifying_key())]);
        for (id, key) in &qr.previous_public_keys {
            let vk = VerifyingKey::from_bytes(key)
                .map_err(|_| "QR_PREVIOUS_PUBLIC_KEYS memuat kunci publik tidak valid")?;
            verifying.insert(id.clone(), vk);
        }
        Ok(Self {
            key_id: qr.key_id.clone(),
            signing,
            verifying,
            facility_name: qr.facility_name.clone(),
        })
    }

    pub fn key_id(&self) -> &str {
        &self.key_id
    }

    /// Token QR untuk dokumen yang ditandatangani dengan kunci aktif.
    pub fn token(&self, id: Uuid, content_sha256: &[u8; 32]) -> String {
        let sig = self
            .signing
            .sign(&message(&self.key_id, id, content_sha256));
        let mut raw = Vec::with_capacity(TOKEN_BYTES);
        raw.extend_from_slice(id.as_bytes());
        raw.extend_from_slice(&sig.to_bytes());
        URL_SAFE_NO_PAD.encode(raw)
    }

    /// `true` bila tanda tangan cocok dengan kunci `key_id` yang tercatat di registry.
    pub fn verify(
        &self,
        key_id: &str,
        id: Uuid,
        content_sha256: &[u8; 32],
        sig: &Signature,
    ) -> bool {
        self.verifying.get(key_id).is_some_and(|vk| {
            vk.verify_strict(&message(key_id, id, content_sha256), sig)
                .is_ok()
        })
    }
}

fn message(key_id: &str, id: Uuid, content_sha256: &[u8; 32]) -> Vec<u8> {
    [CONTEXT, key_id.as_bytes(), id.as_bytes(), content_sha256].concat()
}

/// Pecah token tanpa menyentuh DB. `None` = bentuk tidak valid.
pub fn parse_token(token: &str) -> Option<(Uuid, Signature)> {
    if token.len() > 128 {
        return None;
    }
    let raw = URL_SAFE_NO_PAD.decode(token).ok()?;
    if raw.len() != TOKEN_BYTES {
        return None;
    }
    let id = Uuid::from_slice(&raw[..16]).ok()?;
    let sig = Signature::from_slice(&raw[16..]).ok()?;
    Some((id, sig))
}

pub fn routes() -> Router<AppState> {
    Router::new()
        .route("/documents", post(issue))
        .route("/documents/{id}/revoke", post(revoke))
        .route("/v/{token}", get(verify_public))
}

fn unprocessable(code: &'static str, message: &'static str) -> ApiError {
    ApiError::new(StatusCode::UNPROCESSABLE_ENTITY, code, message)
}

fn parse_sha256_hex(s: &str) -> Option<[u8; 32]> {
    if s.len() != 64 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let mut out = [0u8; 32];
    for (i, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&s[i * 2..i * 2 + 2], 16).ok()?;
    }
    Some(out)
}

#[derive(Deserialize)]
struct IssueRequest {
    doc_type: String,
    doc_number: String,
    /// SHA-256 isi final dokumen, hex 64 karakter.
    content_sha256: String,
}

async fn issue(
    State(state): State<AppState>,
    actor: CurrentUser,
    Json(req): Json<IssueRequest>,
) -> Result<Response, ApiError> {
    actor.require(ISSUE)?;
    let doc_type = req.doc_type.as_str();
    if doc_type.is_empty()
        || doc_type.len() > 64
        || !doc_type
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
    {
        return Err(unprocessable(
            "INVALID_DOC_TYPE",
            "Jenis dokumen wajib, pola [a-z0-9_], maksimal 64 karakter.",
        ));
    }
    let doc_number = req.doc_number.trim();
    if doc_number.is_empty() || doc_number.chars().count() > 128 {
        return Err(unprocessable(
            "INVALID_DOC_NUMBER",
            "Nomor dokumen wajib, maksimal 128 karakter.",
        ));
    }
    let sha = parse_sha256_hex(&req.content_sha256).ok_or_else(|| {
        unprocessable(
            "INVALID_CONTENT_HASH",
            "content_sha256 harus hex 64 karakter.",
        )
    })?;

    let signer = &state.signer;
    let mut tx = state.pool.begin().await?;
    let inserted: Option<(Uuid, DateTime<Utc>)> = sqlx::query_as(
        "INSERT INTO document_registry (doc_type, doc_number, content_sha256, key_id, issued_by) \
         VALUES ($1, $2, $3, $4, $5) \
         ON CONFLICT (doc_type, doc_number) DO NOTHING RETURNING id, issued_at",
    )
    .bind(doc_type)
    .bind(doc_number)
    .bind(&sha[..])
    .bind(signer.key_id())
    .bind(actor.profile.id)
    .fetch_optional(&mut *tx)
    .await?;
    let Some((id, issued_at)) = inserted else {
        return Err(ApiError::new(
            StatusCode::CONFLICT,
            "DOCUMENT_EXISTS",
            "Nomor dokumen untuk jenis ini sudah terdaftar.",
        ));
    };
    let id_str = id.to_string();
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Staff(Some(actor.profile.id)),
            session_id: Some(actor.profile.session_id),
            action: "document.issue",
            resource: Some(("document", &id_str)),
            outcome: Outcome::Success,
            details: json!({ "doc_type": doc_type, "key_id": signer.key_id() }),
        },
    )
    .await?;
    tx.commit().await?;

    let token = signer.token(id, &sha);
    Ok((
        StatusCode::CREATED,
        Json(json!({
            "id": id,
            "issued_at": issued_at,
            "token": token,
            "verify_url": format!("{VERIFY_URL_BASE}{token}"),
        })),
    )
        .into_response())
}

#[derive(Deserialize)]
struct RevokeRequest {
    reason: String,
}

async fn revoke(
    State(state): State<AppState>,
    actor: CurrentUser,
    Path(id): Path<Uuid>,
    Json(req): Json<RevokeRequest>,
) -> Result<Response, ApiError> {
    actor.require(REVOKE)?;
    let reason = req.reason.trim();
    if reason.is_empty() || reason.chars().count() > MAX_REASON_CHARS {
        return Err(unprocessable(
            "INVALID_REASON",
            "Alasan wajib diisi, maksimal 500 karakter.",
        ));
    }

    let mut tx = state.pool.begin().await?;
    let current: Option<Option<DateTime<Utc>>> =
        sqlx::query_scalar("SELECT revoked_at FROM document_registry WHERE id = $1 FOR UPDATE")
            .bind(id)
            .fetch_optional(&mut *tx)
            .await?;
    match current {
        None => {
            return Err(ApiError::new(
                StatusCode::NOT_FOUND,
                "DOCUMENT_NOT_FOUND",
                "Dokumen tidak ditemukan.",
            ));
        }
        Some(Some(_)) => {
            return Err(ApiError::new(
                StatusCode::CONFLICT,
                "DOCUMENT_ALREADY_REVOKED",
                "Dokumen sudah dicabut.",
            ));
        }
        Some(None) => {}
    }
    sqlx::query(
        "UPDATE document_registry SET revoked_at = now(), revoked_by = $2, revoked_reason = $3 \
         WHERE id = $1",
    )
    .bind(id)
    .bind(actor.profile.id)
    .bind(reason)
    .execute(&mut *tx)
    .await?;
    let id_str = id.to_string();
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Staff(Some(actor.profile.id)),
            session_id: Some(actor.profile.session_id),
            action: "document.revoke",
            resource: Some(("document", &id_str)),
            outcome: Outcome::Success,
            // Alasan (teks bebas) tetap di registry, tidak disalin ke audit.
            details: json!({}),
        },
    )
    .await?;
    tx.commit().await?;
    Ok(StatusCode::NO_CONTENT.into_response())
}

/// Publik, tanpa login. Satu jawaban untuk semua alasan tidak valid.
async fn verify_public(
    State(state): State<AppState>,
    Path(token): Path<String>,
) -> Result<Response, ApiError> {
    let invalid = || (StatusCode::NOT_FOUND, Json(json!({ "status": "invalid" }))).into_response();
    let Some((id, sig)) = parse_token(&token) else {
        return Ok(invalid());
    };
    type Row = (
        String,
        String,
        Vec<u8>,
        String,
        DateTime<Utc>,
        Option<DateTime<Utc>>,
    );
    let row: Option<Row> = sqlx::query_as(
        "SELECT doc_type, doc_number, content_sha256, key_id, issued_at, revoked_at \
         FROM document_registry WHERE id = $1",
    )
    .bind(id)
    .fetch_optional(&state.pool)
    .await?;
    let Some((doc_type, doc_number, sha, key_id, issued_at, revoked_at)) = row else {
        return Ok(invalid());
    };
    let Ok(sha) = <[u8; 32]>::try_from(sha.as_slice()) else {
        return Ok(invalid());
    };
    if !state.signer.verify(&key_id, id, &sha, &sig) {
        return Ok(invalid());
    }
    let facility = &state.signer.facility_name;
    let body = match revoked_at {
        Some(at) => json!({
            "status": "revoked",
            "revoked_at": at,
            "doc_type": doc_type,
            "doc_number": doc_number,
            "issued_at": issued_at,
            "facility_name": facility,
        }),
        None => json!({
            "status": "valid",
            "doc_type": doc_type,
            "doc_number": doc_number,
            "issued_at": issued_at,
            "facility_name": facility,
        }),
    };
    Ok((StatusCode::OK, Json(body)).into_response())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn signer(seed: u8, id: &str) -> DocSigner {
        let qr = QrConfig::for_test(id, [seed; 32], Vec::new());
        DocSigner::new(&qr).unwrap()
    }

    #[test]
    fn token_roundtrip_and_tamper_rejected() {
        let s = signer(7, "k1");
        let id = Uuid::new_v4();
        let sha = [9u8; 32];
        let token = s.token(id, &sha);
        let (pid, sig) = parse_token(&token).unwrap();
        assert_eq!(pid, id);
        assert!(s.verify("k1", id, &sha, &sig));
        // Isi berubah, id lain, atau key_id lain → gagal.
        assert!(!s.verify("k1", id, &[8u8; 32], &sig));
        assert!(!s.verify("k1", Uuid::new_v4(), &sha, &sig));
        assert!(!s.verify("k0", id, &sha, &sig));
    }

    #[test]
    fn forged_with_other_key_rejected() {
        let real = signer(7, "k1");
        let forger = signer(8, "k1");
        let id = Uuid::new_v4();
        let sha = [1u8; 32];
        let (_, sig) = parse_token(&forger.token(id, &sha)).unwrap();
        assert!(!real.verify("k1", id, &sha, &sig));
    }

    #[test]
    fn previous_key_still_verifies_after_rotation() {
        let old = signer(7, "k1");
        let id = Uuid::new_v4();
        let sha = [2u8; 32];
        let (_, sig) = parse_token(&old.token(id, &sha)).unwrap();
        let old_pub = old.signing.verifying_key().to_bytes();
        let qr = QrConfig::for_test("k2", [8; 32], vec![("k1".into(), old_pub)]);
        let rotated = DocSigner::new(&qr).unwrap();
        assert_eq!(rotated.key_id(), "k2");
        assert!(rotated.verify("k1", id, &sha, &sig));
    }

    #[test]
    fn malformed_tokens_rejected() {
        assert!(parse_token("").is_none());
        assert!(parse_token("bukan+base64").is_none());
        assert!(parse_token(&URL_SAFE_NO_PAD.encode([0u8; 79])).is_none());
        assert!(parse_token(&"A".repeat(200)).is_none());
    }

    #[test]
    fn sha_hex_parsing() {
        assert_eq!(parse_sha256_hex(&"ab".repeat(32)), Some([0xab; 32]));
        assert!(parse_sha256_hex(&"zz".repeat(32)).is_none());
        assert!(parse_sha256_hex("abc").is_none());
    }
}
