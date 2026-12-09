//! Kelola akun staf (D3, PRD §5): daftar, buat, ubah peran/status, reset kata sandi.
//! Izin `admin.users.manage`. Aksi atas akun sendiri ditolak (harus admin lain), mengikuti pola override.

use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::{Json, Router, routing::get, routing::patch, routing::post};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::json;
use uuid::Uuid;

use crate::AppState;
use crate::audit::{self, Actor, Entry, Outcome};
use crate::auth::ApiError;
use crate::bootstrap::MIN_PASSWORD_CHARS;
use crate::crypto::hash_password;
use crate::rbac::CurrentUser;

pub const MANAGE_USERS: &str = "admin.users.manage";
const MAX_NAME_CHARS: usize = 200;

pub fn routes() -> Router<AppState> {
    Router::new()
        .route("/admin/users", get(list_users).post(create_user))
        .route("/admin/users/{id}", patch(update_user))
        .route("/admin/users/{id}/reset-password", post(reset_password))
        .route("/admin/roles", get(list_roles))
}

#[derive(Serialize)]
struct UserRow {
    id: Uuid,
    username: String,
    full_name: String,
    role: String,
    is_active: bool,
    locked_until: Option<DateTime<Utc>>,
    last_login_at: Option<DateTime<Utc>>,
    created_at: DateTime<Utc>,
}

#[derive(Serialize)]
struct RoleRow {
    code: String,
    name: String,
}

#[derive(Deserialize)]
struct CreateRequest {
    username: String,
    full_name: String,
    role: String,
    password: String,
}

#[derive(Deserialize)]
struct UpdateRequest {
    full_name: Option<String>,
    role: Option<String>,
    is_active: Option<bool>,
}

#[derive(Deserialize)]
struct ResetRequest {
    password: String,
}

fn unprocessable(code: &'static str, message: &'static str) -> ApiError {
    ApiError::new(StatusCode::UNPROCESSABLE_ENTITY, code, message)
}

fn valid_username(u: &str) -> bool {
    (3..=64).contains(&u.len())
        && u.bytes().all(|b| {
            b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'.' | b'_' | b'-')
        })
}

fn check_name(name: &str) -> Result<(), ApiError> {
    if name.is_empty() || name.chars().count() > MAX_NAME_CHARS {
        return Err(unprocessable(
            "INVALID_FULL_NAME",
            "Nama lengkap wajib diisi, maksimal 200 karakter.",
        ));
    }
    Ok(())
}

async fn hash(password: String) -> Result<String, ApiError> {
    if password.chars().count() < MIN_PASSWORD_CHARS {
        return Err(unprocessable(
            "WEAK_PASSWORD",
            "Kata sandi minimal 12 karakter.",
        ));
    }
    tokio::task::spawn_blocking(move || hash_password(&password))
        .await
        .map_err(|_| ApiError::internal())?
        .map_err(|_| ApiError::internal())
}

async fn role_id(state: &AppState, code: &str) -> Result<Uuid, ApiError> {
    sqlx::query_scalar!("SELECT id FROM roles WHERE code = $1", code)
        .fetch_optional(&state.pool)
        .await?
        .ok_or_else(|| unprocessable("UNKNOWN_ROLE", "Peran tidak dikenal."))
}

fn not_self(actor: &CurrentUser, target: Uuid) -> Result<(), ApiError> {
    if actor.profile.id == target {
        // Mencegah admin mengunci diri atau menaikkan peran sendiri; harus admin lain.
        return Err(ApiError::new(
            StatusCode::FORBIDDEN,
            "SELF_CHANGE_FORBIDDEN",
            "Perubahan akun sendiri harus dilakukan admin lain.",
        ));
    }
    Ok(())
}

fn not_found() -> ApiError {
    ApiError::new(
        StatusCode::NOT_FOUND,
        "USER_NOT_FOUND",
        "Staf tidak ditemukan.",
    )
}

async fn fetch_user(state: &AppState, id: Uuid) -> Result<UserRow, ApiError> {
    sqlx::query_as!(
        UserRow,
        "SELECT u.id, u.username, u.full_name, r.code AS role, u.is_active, u.locked_until, \
                u.last_login_at, u.created_at \
         FROM staff_users u JOIN roles r ON r.id = u.role_id WHERE u.id = $1",
        id
    )
    .fetch_optional(&state.pool)
    .await?
    .ok_or_else(not_found)
}

async fn list_users(
    State(state): State<AppState>,
    actor: CurrentUser,
) -> Result<Json<serde_json::Value>, ApiError> {
    actor.require(MANAGE_USERS)?;
    let rows = sqlx::query_as!(
        UserRow,
        "SELECT u.id, u.username, u.full_name, r.code AS role, u.is_active, u.locked_until, \
                u.last_login_at, u.created_at \
         FROM staff_users u JOIN roles r ON r.id = u.role_id ORDER BY lower(u.username)"
    )
    .fetch_all(&state.pool)
    .await?;
    Ok(Json(json!({ "users": rows })))
}

async fn list_roles(
    State(state): State<AppState>,
    actor: CurrentUser,
) -> Result<Json<serde_json::Value>, ApiError> {
    actor.require(MANAGE_USERS)?;
    let rows = sqlx::query_as!(RoleRow, "SELECT code, name FROM roles ORDER BY name")
        .fetch_all(&state.pool)
        .await?;
    Ok(Json(json!({ "roles": rows })))
}

async fn create_user(
    State(state): State<AppState>,
    actor: CurrentUser,
    Json(req): Json<CreateRequest>,
) -> Result<Response, ApiError> {
    actor.require(MANAGE_USERS)?;
    let username = req.username.trim().to_lowercase();
    if !valid_username(&username) {
        return Err(unprocessable(
            "INVALID_USERNAME",
            "Username 3–64 karakter: huruf kecil, angka, titik, garis bawah, strip.",
        ));
    }
    let full_name = req.full_name.trim();
    check_name(full_name)?;
    let role_id = role_id(&state, req.role.trim()).await?;
    let password_hash = hash(req.password).await?;

    let mut tx = state.pool.begin().await?;
    let inserted = sqlx::query_scalar!(
        "INSERT INTO staff_users (username, full_name, password_hash, role_id) \
         VALUES ($1, $2, $3, $4) RETURNING id",
        &username,
        full_name,
        password_hash,
        role_id
    )
    .fetch_one(&mut *tx)
    .await;
    let id = match inserted {
        Ok(id) => id,
        Err(sqlx::Error::Database(e)) if e.is_unique_violation() => {
            return Err(ApiError::new(
                StatusCode::CONFLICT,
                "USERNAME_TAKEN",
                "Username sudah dipakai.",
            ));
        }
        Err(e) => return Err(e.into()),
    };
    let id_str = id.to_string();
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Staff(Some(actor.profile.id)),
            session_id: Some(actor.profile.session_id),
            action: "staff.create",
            resource: Some(("staff_user", &id_str)),
            outcome: Outcome::Success,
            details: json!({ "role": req.role.trim() }),
        },
    )
    .await?;
    tx.commit().await?;
    let user = fetch_user(&state, id).await?;
    Ok((StatusCode::CREATED, Json(user)).into_response())
}

async fn update_user(
    State(state): State<AppState>,
    actor: CurrentUser,
    Path(target): Path<Uuid>,
    Json(req): Json<UpdateRequest>,
) -> Result<Json<UserRow>, ApiError> {
    actor.require(MANAGE_USERS)?;
    not_self(&actor, target)?;
    let full_name = req.full_name.as_deref().map(str::trim);
    if let Some(name) = full_name {
        check_name(name)?;
    }
    let role_id = match req.role.as_deref() {
        Some(code) => Some(role_id(&state, code.trim()).await?),
        None => None,
    };
    let mut fields = Vec::new();
    if full_name.is_some() {
        fields.push("full_name");
    }
    if role_id.is_some() {
        fields.push("role");
    }
    if req.is_active.is_some() {
        fields.push("is_active");
    }
    if fields.is_empty() {
        return Err(unprocessable("NO_CHANGES", "Tidak ada perubahan."));
    }

    let mut tx = state.pool.begin().await?;
    let updated = sqlx::query_scalar!(
        "UPDATE staff_users SET full_name = COALESCE($2, full_name), \
           role_id = COALESCE($3, role_id), is_active = COALESCE($4, is_active), updated_at = now() \
         WHERE id = $1 RETURNING id",
        target,
        full_name,
        role_id,
        req.is_active
    )
    .fetch_optional(&mut *tx)
    .await?;
    if updated.is_none() {
        return Err(not_found());
    }
    if req.is_active == Some(false) {
        revoke_sessions(&mut tx, target).await?;
    }
    let target_str = target.to_string();
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Staff(Some(actor.profile.id)),
            session_id: Some(actor.profile.session_id),
            action: "staff.update",
            resource: Some(("staff_user", &target_str)),
            outcome: Outcome::Success,
            details: json!({ "fields": fields, "role": req.role.as_deref().map(str::trim), "is_active": req.is_active }),
        },
    )
    .await?;
    tx.commit().await?;
    Ok(Json(fetch_user(&state, target).await?))
}

async fn reset_password(
    State(state): State<AppState>,
    actor: CurrentUser,
    Path(target): Path<Uuid>,
    Json(req): Json<ResetRequest>,
) -> Result<Response, ApiError> {
    actor.require(MANAGE_USERS)?;
    not_self(&actor, target)?;
    let password_hash = hash(req.password).await?;
    let mut tx = state.pool.begin().await?;
    let updated = sqlx::query_scalar!(
        "UPDATE staff_users SET password_hash = $2, failed_login_count = 0, locked_until = NULL, \
           updated_at = now() WHERE id = $1 RETURNING id",
        target,
        password_hash
    )
    .fetch_optional(&mut *tx)
    .await?;
    if updated.is_none() {
        return Err(not_found());
    }
    // Sesi lama dicabut agar pemegang kata sandi lama tidak tetap masuk.
    revoke_sessions(&mut tx, target).await?;
    let target_str = target.to_string();
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Staff(Some(actor.profile.id)),
            session_id: Some(actor.profile.session_id),
            action: "staff.password_reset",
            resource: Some(("staff_user", &target_str)),
            outcome: Outcome::Success,
            details: json!({}),
        },
    )
    .await?;
    tx.commit().await?;
    Ok(StatusCode::NO_CONTENT.into_response())
}

async fn revoke_sessions(
    tx: &mut sqlx::Transaction<'_, sqlx::Postgres>,
    user_id: Uuid,
) -> Result<(), ApiError> {
    sqlx::query!(
        "UPDATE active_sessions SET revoked_at = now() WHERE user_id = $1 AND revoked_at IS NULL",
        user_id
    )
    .execute(&mut **tx)
    .await?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::valid_username;

    #[test]
    fn username_format() {
        assert!(valid_username("dr.budi_01"));
        assert!(!valid_username("ab"));
        assert!(!valid_username("Budi"));
        assert!(!valid_username("budi santoso"));
        assert!(!valid_username(&"a".repeat(65)));
    }
}
