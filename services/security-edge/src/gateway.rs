//! Gateway `/api/*` → core-api dengan identitas bertanda tangan (ADR-0013).

use axum::body::{Body, to_bytes};
use axum::extract::{Request, State};
use axum::http::{HeaderMap, HeaderName, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::{Router, routing::any};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use hmac::{Hmac, KeyInit, Mac};
use sha2::{Digest, Sha256};

use crate::AppState;
use crate::auth::ApiError;
use crate::rbac::CurrentUser;

pub const MAX_BODY_BYTES: usize = 10 * 1024 * 1024;

/// Header klien yang boleh diteruskan. Selain ini (cookie, x-myitaru-*, hop-by-hop) dibuang.
const FORWARD_REQUEST: [HeaderName; 5] = [
    header::CONTENT_TYPE,
    header::ACCEPT,
    header::ACCEPT_LANGUAGE,
    header::IF_MATCH,
    header::IF_NONE_MATCH,
];
const FORWARD_RESPONSE: [HeaderName; 5] = [
    header::CONTENT_TYPE,
    header::CACHE_CONTROL,
    header::ETAG,
    header::LOCATION,
    header::CONTENT_DISPOSITION,
];

pub fn routes() -> Router<AppState> {
    Router::new().route("/api/{*rest}", any(proxy))
}

/// String kanonik yang ditandatangani; core-api harus menyusun ulang persis sama.
pub fn canonical(
    method: &str,
    path_and_query: &str,
    timestamp: i64,
    user: &str,
    session: &str,
    permissions: &str,
    body: &[u8],
) -> String {
    let body_hash: String = Sha256::digest(body)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect();
    format!(
        "v1\n{method}\n{path_and_query}\n{timestamp}\n{user}\n{session}\n{permissions}\n{body_hash}"
    )
}

pub fn sign(secret: &[u8], canonical: &str) -> String {
    let mut mac = Hmac::<Sha256>::new_from_slice(secret).expect("HMAC menerima kunci berapa pun");
    mac.update(canonical.as_bytes());
    URL_SAFE_NO_PAD.encode(mac.finalize().into_bytes())
}

fn copy_allowed(from: &HeaderMap, allowed: &[HeaderName]) -> HeaderMap {
    let mut out = HeaderMap::new();
    for name in allowed {
        for value in from.get_all(name) {
            out.append(name.clone(), value.clone());
        }
    }
    out
}

async fn proxy(
    State(state): State<AppState>,
    user: CurrentUser,
    req: Request,
) -> Result<Response, ApiError> {
    let (parts, body) = req.into_parts();
    let body = to_bytes(body, MAX_BODY_BYTES).await.map_err(|_| {
        ApiError::new(
            StatusCode::PAYLOAD_TOO_LARGE,
            "PAYLOAD_TOO_LARGE",
            "Ukuran permintaan melebihi 10 MiB.",
        )
    })?;
    let path_and_query = parts
        .uri
        .path_and_query()
        .map_or_else(|| parts.uri.path().to_owned(), |pq| pq.as_str().to_owned());
    let user_id = user.profile.id.to_string();
    let session_id = user.profile.session_id.to_string();
    let permissions = user
        .permissions
        .iter()
        .map(String::as_str)
        .collect::<Vec<_>>()
        .join(",");
    let timestamp = chrono::Utc::now().timestamp();
    let signature = sign(
        state.internal_auth_secret(),
        &canonical(
            parts.method.as_str(),
            &path_and_query,
            timestamp,
            &user_id,
            &session_id,
            &permissions,
            &body,
        ),
    );

    let upstream = state
        .http
        .request(
            parts.method.clone(),
            format!("{}{path_and_query}", state.core_api_url),
        )
        .headers(copy_allowed(&parts.headers, &FORWARD_REQUEST))
        .header("x-myitaru-user", &user_id)
        .header("x-myitaru-session", &session_id)
        .header("x-myitaru-permissions", &permissions)
        .header("x-myitaru-timestamp", timestamp.to_string())
        .header("x-myitaru-signature", signature)
        .body(body)
        .send()
        .await;
    let unavailable = || {
        ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "CORE_UNAVAILABLE",
            "Layanan inti tidak dapat dihubungi.",
        )
    };
    let upstream = upstream.map_err(|err| {
        // Tanpa URL/isi: hanya jenis kegagalan.
        tracing::warn!(
            timeout = err.is_timeout(),
            connect = err.is_connect(),
            "core-api gagal"
        );
        unavailable()
    })?;
    let status = upstream.status();
    let headers = copy_allowed(upstream.headers(), &FORWARD_RESPONSE);
    let bytes = upstream.bytes().await.map_err(|_| unavailable())?;
    let mut res = Response::new(Body::from(bytes));
    *res.status_mut() = status;
    *res.headers_mut() = headers;
    Ok(res.into_response())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn canonical_format_is_stable() {
        let c = canonical("POST", "/api/v1/x?a=1", 10, "u", "s", "a.b,c.d", b"");
        assert_eq!(
            c,
            "v1\nPOST\n/api/v1/x?a=1\n10\nu\ns\na.b,c.d\n\
             e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
        // Vektor yang sama dipakai test core-api (test_edge_auth.py): kedua sisi wajib cocok.
        assert_eq!(
            sign(b"k1", &c),
            "doQI-r3HUOZc6lr2YoW6EfRsq18wzMMbTvPIZD4j2kU"
        );
        assert_ne!(sign(b"k1", &c), sign(b"k2", &c));
        assert_eq!(sign(b"k1", &c).len(), 43);
    }

    #[test]
    fn only_allowed_headers_copied() {
        let mut h = HeaderMap::new();
        h.insert(header::COOKIE, "myitaru_session=x".parse().unwrap());
        h.insert("x-myitaru-user", "palsu".parse().unwrap());
        h.insert(header::CONTENT_TYPE, "application/json".parse().unwrap());
        let out = copy_allowed(&h, &FORWARD_REQUEST);
        assert_eq!(out.len(), 1);
        assert!(out.contains_key(header::CONTENT_TYPE));
    }
}
