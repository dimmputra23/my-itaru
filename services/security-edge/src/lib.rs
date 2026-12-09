//! Security edge: auth & sesi, Dynamic RBAC, Clinical Safety Engine, audit trail (ADR-0001).

pub mod audit;
pub mod auth;
pub mod bootstrap;
pub mod config;
pub mod crypto;
pub mod documents;
pub mod gateway;
pub mod portal;
pub mod rbac;
pub mod users;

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
    http: reqwest::Client,
    core_api_url: Arc<str>,
    internal_auth_secret: Arc<[u8]>,
    wa_gateway: Option<Arc<config::WaGatewayConfig>>,
}

impl AppState {
    /// Gagal bila kunci publik lama di konfigurasi tidak valid (fail-closed saat start).
    pub fn new(pool: PgPool, config: &Config) -> Result<Self, &'static str> {
        Ok(Self {
            pool,
            session_secret: Arc::from(config.session_secret()),
            session_ttl_hours: config.session_ttl_hours,
            signer: Arc::new(documents::DocSigner::new(&config.qr)?),
            http: reqwest::Client::builder()
                .timeout(Duration::from_secs(30))
                .redirect(reqwest::redirect::Policy::none())
                .build()
                .map_err(|_| "HTTP client gagal dibuat")?,
            core_api_url: Arc::from(config.core_api_url.as_str()),
            internal_auth_secret: Arc::from(config.internal_auth_secret()),
            wa_gateway: config.wa_gateway.clone().map(Arc::new),
        })
    }

    pub(crate) fn internal_auth_secret(&self) -> &[u8] {
        &self.internal_auth_secret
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
        .merge(users::routes())
        .merge(audit::routes())
        .merge(documents::routes())
        .merge(gateway::routes())
        .merge(portal::routes())
        .with_state(state)
}

async fn health(State(state): State<AppState>) -> (StatusCode, Json<Value>) {
    match sqlx::query_scalar!("SELECT 1 AS one")
        .fetch_one(&state.pool)
        .await
    {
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
