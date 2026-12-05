use std::fmt;

pub const MIN_SECRET_BYTES: usize = 32;
pub const DEFAULT_BIND_ADDR: &str = "127.0.0.1:8100";
pub const DEFAULT_SESSION_TTL_HOURS: i64 = 12;

pub struct Config {
    pub bind_addr: String,
    pub session_ttl_hours: i64,
    database_url: String,
    session_secret: Vec<u8>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum ConfigError {
    MissingSessionSecret,
    SessionSecretTooShort(usize),
    MissingDatabaseUrl,
    InvalidSessionTtl,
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
            Self::MissingDatabaseUrl => write!(f, "DATABASE_URL belum diisi"),
            Self::InvalidSessionTtl => write!(f, "SESSION_TTL_HOURS harus bilangan 1..=24"),
        }
    }
}

impl std::error::Error for ConfigError {}

impl fmt::Debug for Config {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Config")
            .field("bind_addr", &self.bind_addr)
            .field("session_ttl_hours", &self.session_ttl_hours)
            .field("database_url", &"[REDACTED]")
            .field("session_secret", &"[REDACTED]")
            .finish()
    }
}

impl Config {
    /// Fail-closed: tanpa nilai bawaan untuk secret dan DATABASE_URL.
    pub fn from_lookup(get: impl Fn(&str) -> Option<String>) -> Result<Self, ConfigError> {
        let non_empty = |k: &str| get(k).filter(|s| !s.is_empty());

        let secret = non_empty("SESSION_SECRET").ok_or(ConfigError::MissingSessionSecret)?;
        if secret.len() < MIN_SECRET_BYTES {
            return Err(ConfigError::SessionSecretTooShort(secret.len()));
        }
        let database_url = non_empty("DATABASE_URL").ok_or(ConfigError::MissingDatabaseUrl)?;
        let session_ttl_hours = match non_empty("SESSION_TTL_HOURS") {
            None => DEFAULT_SESSION_TTL_HOURS,
            Some(v) => v
                .parse::<i64>()
                .ok()
                .filter(|h| (1..=24).contains(h))
                .ok_or(ConfigError::InvalidSessionTtl)?,
        };

        Ok(Self {
            bind_addr: non_empty("BIND_ADDR").unwrap_or_else(|| DEFAULT_BIND_ADDR.to_owned()),
            session_ttl_hours,
            database_url,
            session_secret: secret.into_bytes(),
        })
    }

    pub fn from_env() -> Result<Self, ConfigError> {
        Self::from_lookup(|k| std::env::var(k).ok())
    }

    pub fn database_url(&self) -> &str {
        &self.database_url
    }

    pub fn session_secret(&self) -> &[u8] {
        &self.session_secret
    }
}

#[cfg(test)]
pub(crate) fn lookup<'a>(pairs: &'a [(&'a str, &'a str)]) -> impl Fn(&str) -> Option<String> + 'a {
    move |k| {
        pairs
            .iter()
            .find(|(n, _)| *n == k)
            .map(|(_, v)| (*v).to_owned())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const DB: (&str, &str) = ("DATABASE_URL", "postgresql://u:rahasia-db@h/db");

    fn secret() -> String {
        "x".repeat(MIN_SECRET_BYTES)
    }

    #[test]
    fn missing_secret_fails_closed() {
        let err = Config::from_lookup(lookup(&[DB])).unwrap_err();
        assert_eq!(err, ConfigError::MissingSessionSecret);
    }

    #[test]
    fn short_secret_rejected() {
        let err = Config::from_lookup(lookup(&[("SESSION_SECRET", "pendek"), DB])).unwrap_err();
        assert_eq!(err, ConfigError::SessionSecretTooShort(6));
    }

    #[test]
    fn missing_database_url_fails_closed() {
        let s = secret();
        let err = Config::from_lookup(lookup(&[("SESSION_SECRET", &s)])).unwrap_err();
        assert_eq!(err, ConfigError::MissingDatabaseUrl);
    }

    #[test]
    fn ttl_out_of_range_rejected() {
        let s = secret();
        let pairs = [
            ("SESSION_SECRET", s.as_str()),
            DB,
            ("SESSION_TTL_HOURS", "72"),
        ];
        assert_eq!(
            Config::from_lookup(lookup(&pairs)).unwrap_err(),
            ConfigError::InvalidSessionTtl
        );
    }

    #[test]
    fn valid_config_uses_defaults() {
        let s = secret();
        let cfg = Config::from_lookup(lookup(&[("SESSION_SECRET", &s), DB])).unwrap();
        assert_eq!(cfg.bind_addr, DEFAULT_BIND_ADDR);
        assert_eq!(cfg.session_ttl_hours, DEFAULT_SESSION_TTL_HOURS);
    }

    #[test]
    fn debug_redacts_secrets() {
        let s = "rahasia-".repeat(5);
        let cfg = Config::from_lookup(lookup(&[("SESSION_SECRET", &s), DB])).unwrap();
        let dbg = format!("{cfg:?}");
        assert!(!dbg.contains("rahasia"));
        assert!(dbg.contains("[REDACTED]"));
    }
}
