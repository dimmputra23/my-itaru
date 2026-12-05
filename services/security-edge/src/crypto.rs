//! Hash password (Argon2id) dan token sesi opaque.

use std::sync::LazyLock;

use argon2::Argon2;
use argon2::password_hash::{PasswordHasher, PasswordVerifier};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use hmac::{Hmac, KeyInit, Mac};
use sha2::Sha256;

/// Argon2id v19 dengan parameter bawaan crate (m=19456 KiB, t=2, p=1).
pub fn hash_password(password: &str) -> Result<String, argon2::password_hash::Error> {
    Ok(Argon2::default()
        .hash_password(password.as_bytes())?
        .to_string())
}

pub fn verify_password(password: &str, phc: &str) -> bool {
    Argon2::default()
        .verify_password(password.as_bytes(), phc)
        .is_ok()
}

/// Hash pengganti saat username tidak ada, agar waktu respons setara (anti user-enumeration).
pub static DUMMY_HASH: LazyLock<String> =
    LazyLock::new(|| hash_password("dummy-password-tidak-dipakai").expect("hash dummy"));

pub struct SessionToken {
    /// Nilai cookie; tidak pernah disimpan di DB.
    pub cookie_value: String,
    pub hash: [u8; 32],
}

pub fn new_session_token(secret: &[u8]) -> SessionToken {
    let mut raw = [0u8; 32];
    rand::fill(&mut raw[..]);
    SessionToken {
        cookie_value: URL_SAFE_NO_PAD.encode(raw),
        hash: token_hash(secret, &raw),
    }
}

/// Hash token dari nilai cookie. `None` bila format cookie tidak valid.
pub fn hash_cookie_value(secret: &[u8], cookie_value: &str) -> Option<[u8; 32]> {
    let raw = URL_SAFE_NO_PAD.decode(cookie_value).ok()?;
    (raw.len() == 32).then(|| token_hash(secret, &raw))
}

/// HMAC-SHA256 dengan SESSION_SECRET sebagai pepper: bocornya tabel sesi saja tidak cukup.
fn token_hash(secret: &[u8], raw: &[u8]) -> [u8; 32] {
    let mut mac = Hmac::<Sha256>::new_from_slice(secret).expect("HMAC menerima kunci berapa pun");
    mac.update(raw);
    mac.finalize().into_bytes().into()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn password_roundtrip_is_argon2id() {
        let phc = hash_password("kata-sandi-benar").unwrap();
        assert!(phc.starts_with("$argon2id$v=19$"));
        assert!(verify_password("kata-sandi-benar", &phc));
        assert!(!verify_password("salah", &phc));
    }

    #[test]
    fn verify_rejects_malformed_hash() {
        assert!(!verify_password("apa saja", "bukan-phc"));
    }

    #[test]
    fn session_token_hash_matches_cookie_and_depends_on_secret() {
        let secret = [7u8; 32];
        let t = new_session_token(&secret);
        assert_eq!(hash_cookie_value(&secret, &t.cookie_value), Some(t.hash));
        assert_ne!(hash_cookie_value(&[8u8; 32], &t.cookie_value), Some(t.hash));
    }

    #[test]
    fn malformed_cookie_rejected() {
        assert_eq!(hash_cookie_value(&[7u8; 32], "!!!"), None);
        assert_eq!(hash_cookie_value(&[7u8; 32], "c2hvcnQ"), None);
    }
}
