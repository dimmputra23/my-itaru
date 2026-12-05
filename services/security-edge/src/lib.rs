//! Security edge: auth & sesi, Dynamic RBAC, Clinical Safety Engine, audit trail (ADR-0001).

use std::fmt;

use axum::{Json, Router, routing::get};
use serde_json::{Value, json};

pub const MIN_SECRET_BYTES: usize = 32;
const DEFAULT_BIND_ADDR: &str = "127.0.0.1:8100";

pub struct Config {
    pub bind_addr: String,
    session_secret: Vec<u8>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum ConfigError {
    MissingSessionSecret,
    SessionSecretTooShort(usize),
}

impl fmt::Display for ConfigError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::MissingSessionSecret => write!(f, "SESSION_SECRET belum diisi"),
            Self::SessionSecretTooShort(n) => {
                write!(
                    f,
                    "SESSION_SECRET {n} byte, minimal {MIN_SECRET_BYTES} byte"
                )
            }
        }
    }
}

impl std::error::Error for ConfigError {}

impl fmt::Debug for Config {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Config")
            .field("bind_addr", &self.bind_addr)
            .field("session_secret", &"[REDACTED]")
            .finish()
    }
}

impl Config {
    /// Fail-closed: tanpa secret bawaan; secret < 32 byte ditolak.
    pub fn from_lookup(get: impl Fn(&str) -> Option<String>) -> Result<Self, ConfigError> {
        let secret = get("SESSION_SECRET")
            .filter(|s| !s.is_empty())
            .ok_or(ConfigError::MissingSessionSecret)?;
        if secret.len() < MIN_SECRET_BYTES {
            return Err(ConfigError::SessionSecretTooShort(secret.len()));
        }
        Ok(Self {
            bind_addr: get("BIND_ADDR")
                .filter(|s| !s.is_empty())
                .unwrap_or_else(|| DEFAULT_BIND_ADDR.to_owned()),
            session_secret: secret.into_bytes(),
        })
    }

    pub fn from_env() -> Result<Self, ConfigError> {
        Self::from_lookup(|k| std::env::var(k).ok())
    }

    pub fn session_secret(&self) -> &[u8] {
        &self.session_secret
    }
}

pub fn router() -> Router {
    Router::new().route("/health", get(health))
}

async fn health() -> Json<Value> {
    Json(json!({ "status": "ok" }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::body::Body;
    use axum::http::{Request, StatusCode};
    use http_body_util::BodyExt;
    use tower::ServiceExt;

    fn lookup<'a>(pairs: &'a [(&'a str, &'a str)]) -> impl Fn(&str) -> Option<String> + 'a {
        move |k| {
            pairs
                .iter()
                .find(|(n, _)| *n == k)
                .map(|(_, v)| (*v).to_owned())
        }
    }

    #[test]
    fn missing_secret_fails_closed() {
        let err = Config::from_lookup(lookup(&[])).unwrap_err();
        assert_eq!(err, ConfigError::MissingSessionSecret);
    }

    #[test]
    fn short_secret_rejected() {
        let err = Config::from_lookup(lookup(&[("SESSION_SECRET", "pendek")])).unwrap_err();
        assert_eq!(err, ConfigError::SessionSecretTooShort(6));
    }

    #[test]
    fn valid_secret_uses_default_bind() {
        let secret = "x".repeat(MIN_SECRET_BYTES);
        let cfg = Config::from_lookup(lookup(&[("SESSION_SECRET", &secret)])).unwrap();
        assert_eq!(cfg.bind_addr, DEFAULT_BIND_ADDR);
        assert_eq!(cfg.session_secret().len(), MIN_SECRET_BYTES);
    }

    #[test]
    fn debug_redacts_secret() {
        let secret = "rahasia-".repeat(5);
        let cfg = Config::from_lookup(lookup(&[("SESSION_SECRET", &secret)])).unwrap();
        let dbg = format!("{cfg:?}");
        assert!(!dbg.contains("rahasia"));
        assert!(dbg.contains("[REDACTED]"));
    }

    #[tokio::test]
    async fn health_ok() {
        let res = router()
            .oneshot(Request::get("/health").body(Body::empty()).unwrap())
            .await
            .unwrap();
        assert_eq!(res.status(), StatusCode::OK);
        let body = res.into_body().collect().await.unwrap().to_bytes();
        assert_eq!(&body[..], br#"{"status":"ok"}"#);
    }
}
