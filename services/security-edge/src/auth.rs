//! Auth staf: login, me, logout. Sesi opaque di cookie HttpOnly; DB hanya menyimpan hash token.

use axum::extract::State;
use axum::http::{HeaderMap, HeaderValue, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::{Json, Router, routing::get, routing::post};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::json;
use uuid::Uuid;

use crate::AppState;
use crate::audit::{self, Actor, Entry, Outcome};
use crate::crypto::{DUMMY_HASH, hash_cookie_value, new_session_token, verify_password};
use crate::rbac::CurrentUser;

pub const COOKIE_NAME: &str = "myitaru_session";
pub const MAX_FAILED_LOGINS: i32 = 5;
pub const LOCK_MINUTES: i32 = 15;
const MAX_USER_AGENT: usize = 512;

pub fn routes() -> Router<AppState> {
    Router::new()
        .route("/auth/login", post(login))
        .route("/auth/me", get(me))
        .route("/auth/logout", post(logout))
}

// ---------- error ----------

#[derive(Debug)]
pub struct ApiError {
    status: StatusCode,
    code: &'static str,
    message: &'static str,
}

impl ApiError {
    pub(crate) const fn new(status: StatusCode, code: &'static str, message: &'static str) -> Self {
        Self {
            status,
            code,
            message,
        }
    }

    fn invalid_credentials() -> Self {
        // Pesan sama untuk user tidak ada, password salah, nonaktif, atau terkunci.
        Self {
            status: StatusCode::UNAUTHORIZED,
            code: "INVALID_CREDENTIALS",
            message: "Username atau kata sandi salah, atau akun sedang dikunci.",
        }
    }

    pub(crate) fn unauthenticated() -> Self {
        Self {
            status: StatusCode::UNAUTHORIZED,
            code: "UNAUTHENTICATED",
            message: "Sesi tidak ada atau sudah berakhir.",
        }
    }

    pub(crate) fn internal() -> Self {
        Self {
            status: StatusCode::INTERNAL_SERVER_ERROR,
            code: "INTERNAL_ERROR",
            message: "Terjadi kesalahan internal.",
        }
    }
}

impl From<sqlx::Error> for ApiError {
    fn from(err: sqlx::Error) -> Self {
        // Hanya jenis error yang di-log; pesan Postgres bisa memuat nilai data.
        let kind = db_error_kind(&err);
        tracing::error!(kind, "database error");
        match err {
            sqlx::Error::PoolTimedOut | sqlx::Error::PoolClosed | sqlx::Error::Io(_) => Self {
                status: StatusCode::SERVICE_UNAVAILABLE,
                code: "DATABASE_UNAVAILABLE",
                message: "Database tidak dapat dihubungi.",
            },
            _ => Self::internal(),
        }
    }
}

pub fn db_error_kind(err: &sqlx::Error) -> &'static str {
    match err {
        sqlx::Error::PoolTimedOut => "pool_timed_out",
        sqlx::Error::PoolClosed => "pool_closed",
        sqlx::Error::Io(_) => "io",
        sqlx::Error::Tls(_) => "tls",
        sqlx::Error::Database(_) => "database",
        sqlx::Error::RowNotFound => "row_not_found",
        sqlx::Error::Protocol(_) => "protocol",
        _ => "other",
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let body = Json(json!({ "error": { "code": self.code, "message": self.message } }));
        (self.status, body).into_response()
    }
}

// ---------- payload ----------

#[derive(Deserialize)]
pub struct LoginRequest {
    username: String,
    password: String,
}

#[derive(Clone, Serialize, sqlx::FromRow)]
pub struct StaffProfile {
    #[serde(skip_serializing)]
    pub session_id: Uuid,
    pub id: Uuid,
    pub username: String,
    pub full_name: String,
    pub role: String,
}

struct LoginRow {
    id: Uuid,
    username: String,
    full_name: String,
    role: String,
    password_hash: String,
    is_active: bool,
    locked_until: Option<DateTime<Utc>>,
}

// ---------- handlers ----------

async fn login(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): Json<LoginRequest>,
) -> Result<Response, ApiError> {
    let row = sqlx::query_as!(
        LoginRow,
        "SELECT u.id, u.username, u.full_name, r.code AS role, u.password_hash, \
                u.is_active, u.locked_until \
         FROM staff_users u JOIN roles r ON r.id = u.role_id \
         WHERE lower(u.username) = lower($1)",
        &req.username
    )
    .fetch_optional(&state.pool)
    .await?;

    let phc = row
        .as_ref()
        .map_or_else(|| DUMMY_HASH.clone(), |r| r.password_hash.clone());
    let password = req.password;
    let password_ok = tokio::task::spawn_blocking(move || verify_password(&password, &phc))
        .await
        .map_err(|_| ApiError::internal())?;

    let Some(user) = row else {
        // Username yang dicoba tidak disimpan: bisa berisi salah ketik kata sandi.
        audit_login_denied(&state, None, "unknown_user").await?;
        return Err(ApiError::invalid_credentials());
    };
    let locked = user.locked_until.is_some_and(|t| t > Utc::now());
    if !user.is_active || locked {
        let reason = if user.is_active { "locked" } else { "inactive" };
        audit_login_denied(&state, Some(user.id), reason).await?;
        return Err(ApiError::invalid_credentials());
    }
    if !password_ok {
        record_failure(&state, user.id).await?;
        audit_login_denied(&state, Some(user.id), "bad_password").await?;
        return Err(ApiError::invalid_credentials());
    }

    let token = new_session_token(&state.session_secret);
    let user_agent = headers
        .get(header::USER_AGENT)
        .and_then(|v| v.to_str().ok())
        .map(|s| s.chars().take(MAX_USER_AGENT).collect::<String>());

    let mut tx = state.pool.begin().await?;
    sqlx::query!(
        "UPDATE staff_users SET failed_login_count = 0, locked_until = NULL, \
         last_login_at = now(), updated_at = now() WHERE id = $1",
        user.id
    )
    .execute(&mut *tx)
    .await?;
    let session_id = sqlx::query_scalar!(
        "INSERT INTO active_sessions (user_id, token_hash, expires_at, user_agent) \
         VALUES ($1, $2, now() + make_interval(hours => $3), $4) RETURNING id",
        user.id,
        &token.hash[..],
        i32::try_from(state.session_ttl_hours).map_err(|_| ApiError::internal())?,
        user_agent
    )
    .fetch_one(&mut *tx)
    .await?;
    audit::record(
        &mut *tx,
        Entry {
            actor: Actor::Staff(Some(user.id)),
            session_id: Some(session_id),
            action: "auth.login.success",
            resource: None,
            outcome: Outcome::Success,
            details: json!({}),
        },
    )
    .await?;
    tx.commit().await?;

    let profile = StaffProfile {
        session_id,
        id: user.id,
        username: user.username,
        full_name: user.full_name,
        role: user.role,
    };
    let cookie = session_cookie(
        COOKIE_NAME,
        &token.cookie_value,
        state.session_ttl_hours * 3600,
    );
    Ok((
        [(header::SET_COOKIE, cookie)],
        Json(json!({ "user": profile })),
    )
        .into_response())
}

async fn audit_login_denied(
    state: &AppState,
    user_id: Option<Uuid>,
    reason: &'static str,
) -> Result<(), ApiError> {
    audit::record(
        &state.pool,
        Entry {
            actor: Actor::Staff(user_id),
            session_id: None,
            action: "auth.login.failure",
            resource: None,
            outcome: Outcome::Denied,
            details: json!({ "reason": reason }),
        },
    )
    .await?;
    Ok(())
}

/// Gagal ke-5 mengunci akun 15 menit. Kunci yang sudah lewat mereset hitungan.
async fn record_failure(state: &AppState, user_id: Uuid) -> Result<(), ApiError> {
    sqlx::query!(
        "UPDATE staff_users SET \
           failed_login_count = CASE WHEN locked_until IS NOT NULL AND locked_until <= now() \
                                     THEN 1 ELSE failed_login_count + 1 END, \
           locked_until = CASE \
             WHEN locked_until IS NOT NULL AND locked_until <= now() THEN NULL \
             WHEN failed_login_count + 1 >= $2 THEN now() + make_interval(mins => $3) \
             ELSE locked_until END, \
           updated_at = now() \
         WHERE id = $1",
        user_id,
        MAX_FAILED_LOGINS,
        LOCK_MINUTES
    )
    .execute(&state.pool)
    .await?;
    Ok(())
}

async fn me(user: CurrentUser) -> Json<serde_json::Value> {
    Json(json!({ "user": user.profile, "permissions": user.permissions }))
}

/// Profil staf dari cookie sesi yang masih aktif; memperbarui `last_seen_at`.
pub(crate) async fn authenticate(
    state: &AppState,
    headers: &HeaderMap,
) -> Result<StaffProfile, ApiError> {
    let hash = session_hash(state, headers).ok_or_else(ApiError::unauthenticated)?;
    let profile = sqlx::query_as!(
        StaffProfile,
        "UPDATE active_sessions s SET last_seen_at = now() \
         FROM staff_users u JOIN roles r ON r.id = u.role_id \
         WHERE s.user_id = u.id AND s.token_hash = $1 AND s.revoked_at IS NULL \
           AND s.expires_at > now() AND u.is_active \
         RETURNING s.id AS session_id, u.id, u.username, u.full_name, r.code AS role",
        &hash[..]
    )
    .fetch_optional(&state.pool)
    .await?;
    profile.ok_or_else(ApiError::unauthenticated)
}

async fn logout(State(state): State<AppState>, headers: HeaderMap) -> Result<Response, ApiError> {
    if let Some(hash) = session_hash(&state, &headers) {
        let mut tx = state.pool.begin().await?;
        let revoked = sqlx::query!(
            "UPDATE active_sessions SET revoked_at = now() \
             WHERE token_hash = $1 AND revoked_at IS NULL RETURNING id, user_id",
            &hash[..]
        )
        .fetch_optional(&mut *tx)
        .await?;
        if let Some(revoked) = revoked {
            audit::record(
                &mut *tx,
                Entry {
                    actor: Actor::Staff(Some(revoked.user_id)),
                    session_id: Some(revoked.id),
                    action: "auth.logout",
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
        [(header::SET_COOKIE, session_cookie(COOKIE_NAME, "", 0))],
    )
        .into_response())
}

// ---------- cookie ----------

pub(crate) fn session_cookie(name: &str, value: &str, max_age_secs: i64) -> HeaderValue {
    let cookie = format!(
        "{name}={value}; Max-Age={max_age_secs}; Path=/; HttpOnly; Secure; SameSite=Strict"
    );
    HeaderValue::from_str(&cookie).expect("cookie ASCII")
}

fn session_hash(state: &AppState, headers: &HeaderMap) -> Option<[u8; 32]> {
    let value = cookie_value(headers, COOKIE_NAME)?;
    hash_cookie_value(&state.session_secret, value)
}

pub(crate) fn cookie_value<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    headers
        .get_all(header::COOKIE)
        .iter()
        .filter_map(|v| v.to_str().ok())
        .flat_map(|v| v.split(';'))
        .filter_map(|pair| pair.trim().split_once('='))
        .find(|(k, _)| *k == name)
        .map(|(_, v)| v)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cookie_value_parses_among_others() {
        let mut h = HeaderMap::new();
        h.insert(
            header::COOKIE,
            HeaderValue::from_static("a=1; myitaru_session=abc; b=2"),
        );
        assert_eq!(cookie_value(&h, COOKIE_NAME), Some("abc"));
        assert_eq!(cookie_value(&h, "x"), None);
    }

    #[test]
    fn session_cookie_is_hardened() {
        let c = session_cookie(COOKIE_NAME, "tok", 60);
        let s = c.to_str().unwrap();
        for flag in [
            "HttpOnly",
            "Secure",
            "SameSite=Strict",
            "Path=/",
            "Max-Age=60",
        ] {
            assert!(s.contains(flag), "{flag} hilang");
        }
    }
}
