//! Dynamic RBAC: izin efektif = izin peran ∪ override `allow` − override `deny` (yang belum kedaluwarsa).
//! `deny` selalu menang.

use std::collections::BTreeSet;

use axum::extract::{FromRequestParts, Path, State};
use axum::http::StatusCode;
use axum::http::request::Parts;
use axum::response::{IntoResponse, Response};
use axum::{Json, Router, routing::get, routing::put};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::json;
use uuid::Uuid;

use crate::AppState;
use crate::audit::{self, Actor, Entry, Outcome};
use crate::auth::{ApiError, StaffProfile, authenticate};

pub const MANAGE_OVERRIDES: &str = "rbac.override.manage";
const MAX_REASON_CHARS: usize = 500;

pub struct CurrentUser {
    pub profile: StaffProfile,
    pub permissions: BTreeSet<String>,
}

impl CurrentUser {
    pub fn require(&self, permission: &str) -> Result<(), ApiError> {
        if self.permissions.contains(permission) {
            Ok(())
        } else {
            Err(ApiError::new(
                StatusCode::FORBIDDEN,
                "FORBIDDEN",
                "Anda tidak memiliki izin untuk aksi ini.",
            ))
        }
    }
}

impl FromRequestParts<AppState> for CurrentUser {
    type Rejection = ApiError;

    async fn from_request_parts(parts: &mut Parts, state: &AppState) -> Result<Self, ApiError> {
        let profile = authenticate(state, &parts.headers).await?;
        let permissions = effective_permissions(state, profile.id).await?;
        Ok(Self {
            profile,
            permissions,
        })
    }
}

pub async fn effective_permissions(
    state: &AppState,
    user_id: Uuid,
) -> Result<BTreeSet<String>, ApiError> {
    let rows: Vec<String> = sqlx::query_scalar(
        "SELECT rp.permission FROM role_permissions rp \
           JOIN staff_users u ON u.role_id = rp.role_id WHERE u.id = $1 \
         UNION \
         SELECT permission FROM user_permission_overrides \
           WHERE user_id = $1 AND effect = 'allow' AND (expires_at IS NULL OR expires_at > now()) \
         EXCEPT \
         SELECT permission FROM user_permission_overrides \
           WHERE user_id = $1 AND effect = 'deny' AND (expires_at IS NULL OR expires_at > now())",
    )
    .bind(user_id)
    .fetch_all(&state.pool)
    .await?;
    Ok(rows.into_iter().collect())
}

pub fn routes() -> Router<AppState> {
    Router::new()
        .route("/admin/users/{id}/overrides", get(list_overrides))
        .route(
            "/admin/users/{id}/overrides/{permission}",
            put(put_override).delete(delete_override),
        )
}

#[derive(Serialize, sqlx::FromRow)]
struct OverrideRow {
    permission: String,
    effect: String,
    reason: String,
    granted_by: Uuid,
    expires_at: Option<DateTime<Utc>>,
    created_at: DateTime<Utc>,
}

#[derive(Deserialize, Clone, Copy)]
#[serde(rename_all = "lowercase")]
enum Effect {
    Allow,
    Deny,
}

impl Effect {
    const fn as_str(self) -> &'static str {
        match self {
            Self::Allow => "allow",
            Self::Deny => "deny",
        }
    }
}

#[derive(Deserialize)]
struct OverrideRequest {
    effect: Effect,
    reason: String,
    expires_at: Option<DateTime<Utc>>,
}

fn unprocessable(code: &'static str, message: &'static str) -> ApiError {
    ApiError::new(StatusCode::UNPROCESSABLE_ENTITY, code, message)
}

async fn ensure_target(
    state: &AppState,
    actor: &CurrentUser,
    target: Uuid,
) -> Result<(), ApiError> {
    actor.require(MANAGE_OVERRIDES)?;
    if actor.profile.id == target {
        // Mencegah eskalasi diri sendiri; override harus diberikan admin lain.
        return Err(ApiError::new(
            StatusCode::FORBIDDEN,
            "SELF_OVERRIDE_FORBIDDEN",
            "Override untuk akun sendiri harus diberikan admin lain.",
        ));
    }
    let exists: bool =
        sqlx::query_scalar("SELECT EXISTS (SELECT 1 FROM staff_users WHERE id = $1)")
            .bind(target)
            .fetch_one(&state.pool)
            .await?;
    if exists {
        Ok(())
    } else {
        Err(ApiError::new(
            StatusCode::NOT_FOUND,
            "USER_NOT_FOUND",
            "Staf tidak ditemukan.",
        ))
    }
}

async fn list_overrides(
    State(state): State<AppState>,
    actor: CurrentUser,
    Path(target): Path<Uuid>,
) -> Result<Json<serde_json::Value>, ApiError> {
    actor.require(MANAGE_OVERRIDES)?;
    let rows: Vec<OverrideRow> = sqlx::query_as(
        "SELECT permission, effect, reason, granted_by, expires_at, created_at \
         FROM user_permission_overrides WHERE user_id = $1 ORDER BY permission",
    )
    .bind(target)
    .fetch_all(&state.pool)
    .await?;
    Ok(Json(json!({ "overrides": rows })))
}

async fn put_override(
    State(state): State<AppState>,
    actor: CurrentUser,
    Path((target, permission)): Path<(Uuid, String)>,
    Json(req): Json<OverrideRequest>,
) -> Result<Response, ApiError> {
    ensure_target(&state, &actor, target).await?;

    let reason = req.reason.trim();
    if reason.is_empty() || reason.chars().count() > MAX_REASON_CHARS {
        return Err(unprocessable(
            "INVALID_REASON",
            "Alasan wajib diisi, maksimal 500 karakter.",
        ));
    }
    if req.expires_at.is_some_and(|t| t <= Utc::now()) {
        return Err(unprocessable(
            "INVALID_EXPIRY",
            "Waktu kedaluwarsa harus di masa depan.",
        ));
    }
    // Hanya izin yang dikenal katalog (dimiliki minimal satu peran) yang boleh di-override.
    let known: bool =
        sqlx::query_scalar("SELECT EXISTS (SELECT 1 FROM role_permissions WHERE permission = $1)")
            .bind(&permission)
            .fetch_one(&state.pool)
            .await?;
    if !known {
        return Err(unprocessable(
            "UNKNOWN_PERMISSION",
            "Izin tidak dikenal katalog.",
        ));
    }

    let mut tx = state.pool.begin().await?;
    sqlx::query(
        "INSERT INTO user_permission_overrides (user_id, permission, effect, reason, granted_by, expires_at) \
         VALUES ($1, $2, $3, $4, $5, $6) \
         ON CONFLICT (user_id, permission) DO UPDATE SET \
           effect = EXCLUDED.effect, reason = EXCLUDED.reason, granted_by = EXCLUDED.granted_by, \
           expires_at = EXCLUDED.expires_at, created_at = now()",
    )
    .bind(target)
    .bind(&permission)
    .bind(req.effect.as_str())
    .bind(reason)
    .bind(actor.profile.id)
    .bind(req.expires_at)
    .execute(&mut *tx)
    .await?;
    let target_str = target.to_string();
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Staff(Some(actor.profile.id)),
            session_id: Some(actor.profile.session_id),
            action: "rbac.override.set",
            resource: Some(("staff_user", &target_str)),
            outcome: Outcome::Success,
            // Alasan (teks bebas) tetap di tabel override, tidak disalin ke audit.
            details: json!({
                "permission": permission,
                "effect": req.effect.as_str(),
                "expires_at": req.expires_at,
            }),
        },
    )
    .await?;
    tx.commit().await?;
    Ok(StatusCode::NO_CONTENT.into_response())
}

async fn delete_override(
    State(state): State<AppState>,
    actor: CurrentUser,
    Path((target, permission)): Path<(Uuid, String)>,
) -> Result<Response, ApiError> {
    ensure_target(&state, &actor, target).await?;
    let mut tx = state.pool.begin().await?;
    let deleted =
        sqlx::query("DELETE FROM user_permission_overrides WHERE user_id = $1 AND permission = $2")
            .bind(target)
            .bind(&permission)
            .execute(&mut *tx)
            .await?
            .rows_affected();
    if deleted > 0 {
        let target_str = target.to_string();
        audit::record(
            &mut *tx,
            Entry {
                actor: Actor::Staff(Some(actor.profile.id)),
                session_id: Some(actor.profile.session_id),
                action: "rbac.override.delete",
                resource: Some(("staff_user", &target_str)),
                outcome: Outcome::Success,
                details: json!({ "permission": permission }),
            },
        )
        .await?;
    }
    tx.commit().await?;
    Ok(StatusCode::NO_CONTENT.into_response())
}
