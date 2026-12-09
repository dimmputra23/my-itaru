use std::fmt;

use base64::Engine;
use base64::engine::general_purpose::STANDARD;

pub const MIN_SECRET_BYTES: usize = 32;
pub const DEFAULT_BIND_ADDR: &str = "127.0.0.1:8100";
pub const DEFAULT_SESSION_TTL_HOURS: i64 = 12;
pub const DEFAULT_CORE_API_URL: &str = "http://127.0.0.1:8000";

pub struct Config {
    pub bind_addr: String,
    pub session_ttl_hours: i64,
    database_url: String,
    session_secret: Vec<u8>,
    /// Kunci tanda tangan QR (ADR-0010-b).
    pub qr: QrConfig,
    /// Gateway ke core-api (ADR-0013).
    pub core_api_url: String,
    internal_auth_secret: Vec<u8>,
    /// WA Gateway Laravel untuk OTP portal (ADR-0030/0036); `None` → endpoint OTP 503.
    pub wa_gateway: Option<WaGatewayConfig>,
}

#[derive(Clone)]
pub struct WaGatewayConfig {
    pub url: String,
    token: String,
}

impl WaGatewayConfig {
    pub fn token(&self) -> &str {
        &self.token
    }
}

pub struct QrConfig {
    pub key_id: String,
    pub facility_name: String,
    seed: [u8; 32],
    /// Kunci publik lama (key_id, kunci) agar dokumen lama tetap terverifikasi setelah rotasi.
    pub previous_public_keys: Vec<(String, [u8; 32])>,
}

impl QrConfig {
    pub fn seed(&self) -> &[u8; 32] {
        &self.seed
    }

    #[cfg(test)]
    pub(crate) fn for_test(
        key_id: &str,
        seed: [u8; 32],
        previous_public_keys: Vec<(String, [u8; 32])>,
    ) -> Self {
        Self {
            key_id: key_id.to_owned(),
            facility_name: "RS Uji".to_owned(),
            seed,
            previous_public_keys,
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum ConfigError {
    MissingSessionSecret,
    SessionSecretTooShort(usize),
    MissingDatabaseUrl,
    InvalidSessionTtl,
    MissingQrSigningKey,
    InvalidQrSigningKey,
    InvalidQrKeyId,
    MissingFacilityName,
    InvalidQrPreviousKeys,
    MissingInternalSecret,
    InternalSecretTooShort(usize),
    InvalidCoreApiUrl,
    InvalidWaGatewayUrl,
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
            Self::MissingQrSigningKey => write!(f, "QR_SIGNING_KEY belum diisi"),
            Self::InvalidQrSigningKey => {
                write!(f, "QR_SIGNING_KEY harus base64 dari seed 32 byte")
            }
            Self::InvalidQrKeyId => write!(f, "QR_SIGNING_KEY_ID wajib, pola [a-z0-9_-]{{1,32}}"),
            Self::MissingFacilityName => write!(f, "FACILITY_NAME belum diisi"),
            Self::MissingInternalSecret => write!(f, "INTERNAL_AUTH_SECRET belum diisi"),
            Self::InternalSecretTooShort(n) => write!(
                f,
                "INTERNAL_AUTH_SECRET {n} byte, minimal {MIN_SECRET_BYTES} byte"
            ),
            Self::InvalidCoreApiUrl => {
                write!(f, "CORE_API_URL harus http://host:port tanpa path")
            }
            Self::InvalidWaGatewayUrl => {
                write!(f, "WA_GATEWAY_URL harus http://host:port tanpa path")
            }
            Self::InvalidQrPreviousKeys => write!(
                f,
                "QR_PREVIOUS_PUBLIC_KEYS harus berbentuk id:base64[,id:base64]"
            ),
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
            .field("qr_key_id", &self.qr.key_id)
            .field("qr_signing_key", &"[REDACTED]")
            .field("core_api_url", &self.core_api_url)
            .field("internal_auth_secret", &"[REDACTED]")
            .field("wa_gateway_configured", &self.wa_gateway.is_some())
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

        let seed = non_empty("QR_SIGNING_KEY").ok_or(ConfigError::MissingQrSigningKey)?;
        let seed = decode_key(&seed).ok_or(ConfigError::InvalidQrSigningKey)?;
        let key_id = non_empty("QR_SIGNING_KEY_ID")
            .filter(|k| valid_key_id(k))
            .ok_or(ConfigError::InvalidQrKeyId)?;
        let facility_name = non_empty("FACILITY_NAME")
            .map(|s| s.trim().to_owned())
            .filter(|s| !s.is_empty())
            .ok_or(ConfigError::MissingFacilityName)?;
        let previous_public_keys = match non_empty("QR_PREVIOUS_PUBLIC_KEYS") {
            None => Vec::new(),
            Some(v) => v
                .split(',')
                .map(|pair| {
                    let (id, key) = pair.trim().split_once(':')?;
                    (valid_key_id(id) && id != key_id).then_some(())?;
                    Some((id.to_owned(), decode_key(key)?))
                })
                .collect::<Option<Vec<_>>>()
                .ok_or(ConfigError::InvalidQrPreviousKeys)?,
        };

        let internal =
            non_empty("INTERNAL_AUTH_SECRET").ok_or(ConfigError::MissingInternalSecret)?;
        if internal.len() < MIN_SECRET_BYTES {
            return Err(ConfigError::InternalSecretTooShort(internal.len()));
        }
        let core_api_url = internal_http_url(
            &non_empty("CORE_API_URL").unwrap_or_else(|| DEFAULT_CORE_API_URL.to_owned()),
        )
        .ok_or(ConfigError::InvalidCoreApiUrl)?;
        // Opsional: tanpa URL dan token keduanya, OTP portal menjawab 503 (bukan mock).
        let wa_gateway = match (non_empty("WA_GATEWAY_URL"), non_empty("WA_GATEWAY_TOKEN")) {
            (Some(url), Some(token)) => Some(WaGatewayConfig {
                url: internal_http_url(&url).ok_or(ConfigError::InvalidWaGatewayUrl)?,
                token,
            }),
            _ => None,
        };

        Ok(Self {
            bind_addr: non_empty("BIND_ADDR").unwrap_or_else(|| DEFAULT_BIND_ADDR.to_owned()),
            session_ttl_hours,
            database_url,
            session_secret: secret.into_bytes(),
            qr: QrConfig {
                key_id,
                facility_name,
                seed,
                previous_public_keys,
            },
            core_api_url,
            internal_auth_secret: internal.into_bytes(),
            wa_gateway,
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

    pub fn internal_auth_secret(&self) -> &[u8] {
        &self.internal_auth_secret
    }
}

/// Hanya http polos ke host internal (reqwest dibangun tanpa TLS); path diatur pemanggil.
fn internal_http_url(url: &str) -> Option<String> {
    let url = url.trim_end_matches('/');
    let host = url.strip_prefix("http://")?;
    (!host.is_empty() && !host.contains(['/', '?', '#', '@'])).then(|| url.to_owned())
}

fn decode_key(b64: &str) -> Option<[u8; 32]> {
    STANDARD.decode(b64.trim()).ok()?.try_into().ok()
}

fn valid_key_id(k: &str) -> bool {
    (1..=32).contains(&k.len())
        && k.bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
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
    // base64 dari 32 byte 0x07.
    const SEED: &str = "BwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwc=";
    const QR: [(&str, &str); 4] = [
        ("QR_SIGNING_KEY", SEED),
        ("QR_SIGNING_KEY_ID", "k1"),
        ("FACILITY_NAME", "RS Uji"),
        (
            "INTERNAL_AUTH_SECRET",
            "rahasia-internal-rahasia-internal-1234",
        ),
    ];

    fn with_qr<'a>(base: &[(&'a str, &'a str)]) -> Vec<(&'a str, &'a str)> {
        base.iter().copied().chain(QR).collect()
    }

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
        let cfg = Config::from_lookup(lookup(&with_qr(&[("SESSION_SECRET", &s), DB]))).unwrap();
        assert_eq!(cfg.bind_addr, DEFAULT_BIND_ADDR);
        assert_eq!(cfg.session_ttl_hours, DEFAULT_SESSION_TTL_HOURS);
        assert_eq!(cfg.core_api_url, DEFAULT_CORE_API_URL);
    }

    #[test]
    fn debug_redacts_secrets() {
        let s = "rahasia-".repeat(5);
        let cfg = Config::from_lookup(lookup(&with_qr(&[("SESSION_SECRET", &s), DB]))).unwrap();
        let dbg = format!("{cfg:?}");
        assert!(!dbg.contains("rahasia"));
        assert!(dbg.contains("[REDACTED]"));
        assert!(!dbg.contains(SEED));
        assert!(!dbg.contains("rahasia-internal"));
    }

    fn qr_err(extra: &[(&str, &str)], drop: &str) -> ConfigError {
        let s = secret();
        let mut pairs: Vec<_> = with_qr(&[("SESSION_SECRET", s.as_str()), DB])
            .into_iter()
            .filter(|(k, _)| *k != drop)
            .collect();
        pairs.extend_from_slice(extra);
        // Nilai terakhir menang untuk kunci ganda.
        let get = |k: &str| {
            pairs
                .iter()
                .rev()
                .find(|(n, _)| *n == k)
                .map(|(_, v)| (*v).to_owned())
        };
        Config::from_lookup(get).unwrap_err()
    }

    #[test]
    fn gateway_settings_fail_closed() {
        assert_eq!(
            qr_err(&[], "INTERNAL_AUTH_SECRET"),
            ConfigError::MissingInternalSecret
        );
        assert_eq!(
            qr_err(&[("INTERNAL_AUTH_SECRET", "pendek")], ""),
            ConfigError::InternalSecretTooShort(6)
        );
        for bad in ["https://core:8000", "http://", "http://h/x", "ftp://h"] {
            assert_eq!(
                qr_err(&[("CORE_API_URL", bad)], ""),
                ConfigError::InvalidCoreApiUrl,
                "{bad}"
            );
        }
    }

    #[test]
    fn wa_gateway_optional_but_validated() {
        let s = secret();
        let base = with_qr(&[("SESSION_SECRET", &s), DB]);
        assert!(
            Config::from_lookup(lookup(&base))
                .unwrap()
                .wa_gateway
                .is_none()
        );
        let mut half = base.clone();
        half.push(("WA_GATEWAY_URL", "http://wa:8080"));
        assert!(
            Config::from_lookup(lookup(&half))
                .unwrap()
                .wa_gateway
                .is_none()
        );
        let mut full = half.clone();
        full.push(("WA_GATEWAY_TOKEN", "token-rahasia-wa"));
        let cfg = Config::from_lookup(lookup(&full)).unwrap();
        assert_eq!(cfg.wa_gateway.as_ref().unwrap().url, "http://wa:8080");
        assert!(!format!("{cfg:?}").contains("token-rahasia-wa"));
        assert_eq!(
            qr_err(
                &[("WA_GATEWAY_URL", "https://wa"), ("WA_GATEWAY_TOKEN", "t")],
                ""
            ),
            ConfigError::InvalidWaGatewayUrl
        );
    }

    #[test]
    fn qr_settings_fail_closed() {
        assert_eq!(
            qr_err(&[], "QR_SIGNING_KEY"),
            ConfigError::MissingQrSigningKey
        );
        assert_eq!(
            qr_err(&[("QR_SIGNING_KEY", "cGVuZGVr")], ""),
            ConfigError::InvalidQrSigningKey
        );
        assert_eq!(
            qr_err(&[], "QR_SIGNING_KEY_ID"),
            ConfigError::InvalidQrKeyId
        );
        assert_eq!(
            qr_err(&[("QR_SIGNING_KEY_ID", "K 1")], ""),
            ConfigError::InvalidQrKeyId
        );
        assert_eq!(
            qr_err(&[("FACILITY_NAME", "  ")], ""),
            ConfigError::MissingFacilityName
        );
        assert_eq!(
            qr_err(&[("QR_PREVIOUS_PUBLIC_KEYS", "k0:salah")], ""),
            ConfigError::InvalidQrPreviousKeys
        );
        // key_id lama tidak boleh sama dengan yang aktif.
        let dup = format!("k1:{SEED}");
        assert_eq!(
            qr_err(&[("QR_PREVIOUS_PUBLIC_KEYS", dup.as_str())], ""),
            ConfigError::InvalidQrPreviousKeys
        );
    }
}
