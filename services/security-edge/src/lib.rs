//! Security edge: auth & sesi, Dynamic RBAC, Clinical Safety Engine, audit trail (ADR-0001).

pub mod audit;
pub mod auth;
pub mod bootstrap;
pub mod config;
pub mod crypto;
pub mod documents;
pub mod rbac;

use std::sync::Arc;
use std::time::Duration;

use axum::extract::State;
use axum::http::StatusCode;
use axum::{Json, Router, routing::get};
use serde_json::{Value, json};
use sqlx::PgPool;
use sqlx::postgres::PgPoolOptions;

pub use config::{Config, ConfigError, MIN_SECRET_BYTES};

#[derive(Clone)]
pub struct AppState {
    pub pool: PgPool,
    session_secret: Arc<[u8]>,
    session_ttl_hours: i64,
    signer: Arc<documents::DocSigner>,
}

impl AppState {
    /// Gagal bila kunci publik lama di konfigurasi tidak valid (fail-closed saat start).
    pub fn new(pool: PgPool, config: &Config) -> Result<Self, &'static str> {
        Ok(Self {
            pool,
            session_secret: Arc::from(config.session_secret()),
            session_ttl_hours: config.session_ttl_hours,
            signer: Arc::new(documents::DocSigner::new(&config.qr)?),
        })
    }
}

/// Pool lazy: service tetap hidup bila DB mati, dan /health melaporkannya dengan jujur.
pub fn lazy_pool(config: &Config) -> Result<PgPool, sqlx::Error> {
    PgPoolOptions::new()
        .max_connections(10)
        .acquire_timeout(Duration::from_secs(3))
        .connect_lazy(config.database_url())
}

pub fn router(state: AppState) -> Router {
    Router::new()
        .route("/health", get(health))
        .merge(auth::routes())
        .merge(rbac::routes())
        .merge(audit::routes())
        .merge(documents::routes())
        .with_state(state)
}

async fn health(State(state): State<AppState>) -> (StatusCode, Json<Value>) {
    match sqlx::query("SELECT 1").execute(&state.pool).await {
        Ok(_) => (
            StatusCode::OK,
            Json(json!({ "status": "ok", "checks": { "database": "ok" } })),
        ),
        Err(err) => {
            tracing::warn!(kind = auth::db_error_kind(&err), "database ping gagal");
            (
                StatusCode::SERVICE_UNAVAILABLE,
                Json(json!({ "status": "degraded", "checks": { "database": "error" } })),
            )
        }
    }
}
