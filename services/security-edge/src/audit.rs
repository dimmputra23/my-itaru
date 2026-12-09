//! Penulis dan verifier audit trail (ADR-0010-a). Hash, urutan, dan waktu diisi trigger DB.
//! `details` hanya boleh berisi ID dan kode: tanpa nama, NIK, No RM, diagnosis, atau teks bebas.

use axum::extract::State;
use axum::{Json, Router, routing::get};
use serde::Serialize;
use serde_json::Value;
use sqlx::PgExecutor;
use uuid::Uuid;

use crate::AppState;
use crate::auth::ApiError;
use crate::rbac::CurrentUser;

pub const READ_AUDIT: &str = "audit.read";

#[derive(Clone, Copy)]
pub enum Actor {
    Staff(Option<Uuid>),
    /// ID `patient_accounts`; bukan No. RM.
    Patient(Option<Uuid>),
    System,
}

#[derive(Clone, Copy)]
pub enum Outcome {
    Success,
    Denied,
}

pub struct Entry<'a> {
    pub actor: Actor,
    pub session_id: Option<Uuid>,
    pub action: &'static str,
    pub resource: Option<(&'static str, &'a str)>,
    pub outcome: Outcome,
    pub details: Value,
}

pub async fn record<'e>(exec: impl PgExecutor<'e>, entry: Entry<'_>) -> Result<(), sqlx::Error> {
    let (kind, user) = match entry.actor {
        Actor::Staff(id) => ("staff", id),
        Actor::Patient(id) => ("patient", id),
        Actor::System => ("system", None),
    };
    let outcome = match entry.outcome {
        Outcome::Success => "success",
        Outcome::Denied => "denied",
    };
    sqlx::query!(
        "INSERT INTO audit_events \
           (actor_kind, actor_user_id, session_id, action, resource_type, resource_id, outcome, details) \
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
        kind,
        user,
        entry.session_id,
        entry.action,
        entry.resource.map(|r| r.0),
        entry.resource.map(|r| r.1),
        outcome,
        entry.details
    )
    .execute(exec)
    .await?;
    Ok(())
}

#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct VerifyReport {
    pub checked: i64,
    pub intact: bool,
    pub first_broken_id: Option<i64>,
    pub last_id: Option<i64>,
    /// Hash baris terakhir (hex); inilah jangkar yang disalin ke backup off-site.
    pub last_hash: Option<String>,
}

pub async fn verify<'e>(exec: impl PgExecutor<'e>) -> Result<VerifyReport, sqlx::Error> {
    let report = sqlx::query!(
        "SELECT checked AS \"checked!\", first_broken_id, last_id, last_hash FROM audit_verify()"
    )
    .fetch_one(exec)
    .await?;
    Ok(VerifyReport {
        checked: report.checked,
        intact: report.first_broken_id.is_none(),
        first_broken_id: report.first_broken_id,
        last_id: report.last_id,
        last_hash: report
            .last_hash
            .map(|h| h.iter().map(|b| format!("{b:02x}")).collect()),
    })
}

pub fn routes() -> Router<AppState> {
    Router::new().route("/admin/audit/verify", get(verify_handler))
}

async fn verify_handler(
    State(state): State<AppState>,
    user: CurrentUser,
) -> Result<Json<VerifyReport>, ApiError> {
    user.require(READ_AUDIT)?;
    Ok(Json(verify(&state.pool).await?))
}
