//! Gateway `/api/*` → core-api dengan identitas bertanda tangan (ADR-0013).
//! `/api/v1/patient/*` hanya untuk sesi pasien portal, domain tanda tangan `patient-v1` (ADR-0040).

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
use crate::auth::{self, ApiError, StaffProfile};
use crate::portal;
use crate::rbac::{self, CurrentUser};

pub const MAX_BODY_BYTES: usize = 10 * 1024 * 1024;
/// Prefiks rute pasien; rute lain tidak pernah menerima cookie pasien, dan sebaliknya.
pub const PATIENT_PREFIX: &str = "/api/v1/patient/";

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
/// `scheme` memisahkan domain: staf `v1`, pasien `patient-v1`.
#[allow(clippy::too_many_arguments)]
pub fn canonical(
    scheme: &str,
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
        "{scheme}\n{method}\n{path_and_query}\n{timestamp}\n{user}\n{session}\n{permissions}\n{body_hash}"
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

async fn proxy(State(state): State<AppState>, req: Request) -> Result<Response, ApiError> {
    let (parts, body) = req.into_parts();
    // Identitas yang ditandatangani: (scheme, [(header, nilai); 3]).
    let (scheme, ident) = if parts.uri.path().starts_with(PATIENT_PREFIX) {
        let p = portal::authenticate_patient(&state, &parts.headers).await?;
        (
            "patient-v1",
            [
                ("x-myitaru-patient-account", p.account_id.to_string()),
                ("x-myitaru-session", p.session_id.to_string()),
                ("x-myitaru-patient", p.patient_id.to_string()),
            ],
        )
    } else {
        let user = gateway_user(&state, &parts.headers).await?;
        let permissions = user
            .permissions
            .iter()
            .map(String::as_str)
            .collect::<Vec<_>>()
            .join(",");
        (
            "v1",
            [
                ("x-myitaru-user", user.profile.id.to_string()),
                ("x-myitaru-session", user.profile.session_id.to_string()),
                ("x-myitaru-permissions", permissions),
            ],
        )
    };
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
    let timestamp = chrono::Utc::now().timestamp();
    let signature = sign(
        state.internal_auth_secret(),
        &canonical(
            scheme,
            parts.method.as_str(),
            &path_and_query,
            timestamp,
            &ident[0].1,
            &ident[1].1,
            &ident[2].1,
            &body,
        ),
    );

    let mut upstream = state
        .http
        .request(
            parts.method.clone(),
            format!("{}{path_and_query}", state.core_api_url),
        )
        .headers(copy_allowed(&parts.headers, &FORWARD_REQUEST));
    for (name, value) in &ident {
        upstream = upstream.header(*name, value);
    }
    let upstream = upstream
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

async fn gateway_user(state: &AppState, headers: &HeaderMap) -> Result<CurrentUser, ApiError> {
    let has_api_key = headers.get_all(header::AUTHORIZATION).iter().any(|value| {
        value
            .to_str()
            .ok()
            .and_then(|value| value.split_once(' '))
            .is_some_and(|(scheme, token)| {
                scheme.eq_ignore_ascii_case("Bearer") && token.starts_with("myi_")
            })
    });
    if has_api_key {
        let token = api_key_token(headers)?;
        return api_key_user(state, token).await;
    }

    let profile = auth::authenticate(state, headers).await?;
    let permissions = rbac::effective_permissions(state, profile.id).await?;
    Ok(CurrentUser {
        profile,
        permissions,
    })
}

fn api_key_token(headers: &HeaderMap) -> Result<&str, ApiError> {
    let values = headers.get_all(header::AUTHORIZATION);
    if values.iter().count() != 1 {
        return Err(ApiError::unauthenticated());
    }
    let value = values
        .iter()
        .next()
        .and_then(|value| value.to_str().ok())
        .ok_or_else(ApiError::unauthenticated)?;
    let (scheme, token) = value
        .split_once(' ')
        .ok_or_else(ApiError::unauthenticated)?;
    if !scheme.eq_ignore_ascii_case("Bearer")
        || token.len() != 47
        || !token.starts_with("myi_")
        || !token
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'-'))
    {
        return Err(ApiError::unauthenticated());
    }
    Ok(token)
}

struct ApiKeyIdentity {
    session_id: uuid::Uuid,
    id: uuid::Uuid,
    username: String,
    full_name: String,
    role: String,
    permissions: Vec<String>,
}

async fn api_key_user(state: &AppState, token: &str) -> Result<CurrentUser, ApiError> {
    let key_hash = Sha256::digest(token.as_bytes());
    let prefix = &token[..12];
    let row = sqlx::query_as!(
        ApiKeyIdentity,
        "SELECT k.id AS session_id, u.id, u.username, u.full_name, r.code AS role, k.permissions \
         FROM api_keys k \
         JOIN staff_users u ON u.id = k.created_by \
         JOIN roles r ON r.id = u.role_id \
         WHERE k.key_prefix = $1 AND k.key_hash = $2 AND k.revoked_at IS NULL \
           AND (k.expires_at IS NULL OR k.expires_at > now()) AND u.is_active \
           AND cardinality(k.permissions) > 0 \
           AND NOT EXISTS ( \
             SELECT 1 FROM unnest(k.permissions) AS kp(permission) \
             WHERE kp.permission IN ('admin.api_keys.manage', 'rbac.override.manage') \
               OR NOT EXISTS ( \
                 SELECT 1 FROM role_permissions rp WHERE rp.permission = kp.permission \
               ) \
           )",
        prefix,
        &key_hash[..]
    )
    .fetch_optional(&state.pool)
    .await?
    .ok_or_else(ApiError::unauthenticated)?;

    Ok(CurrentUser {
        profile: StaffProfile {
            session_id: row.session_id,
            id: row.id,
            username: row.username,
            full_name: row.full_name,
            role: row.role,
        },
        permissions: row.permissions.into_iter().collect(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn canonical_format_is_stable() {
        let c = canonical("v1", "POST", "/api/v1/x?a=1", 10, "u", "s", "a.b,c.d", b"");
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
    fn patient_scheme_is_separate_domain() {
        let staff = canonical(
            "v1",
            "GET",
            "/api/v1/patient/profile",
            10,
            "a",
            "s",
            "p",
            b"",
        );
        let patient = canonical(
            "patient-v1",
            "GET",
            "/api/v1/patient/profile",
            10,
            "a",
            "s",
            "p",
            b"",
        );
        assert_ne!(sign(b"k1", &staff), sign(b"k1", &patient));
        // Vektor sama dengan test_patient_portal.py.
        assert_eq!(
            sign(b"k1", &patient),
            "1ASTMCunDpJ58_BDAyFtJ4u9nLB_tOl7Q3UYekd_2e8"
        );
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

    #[test]
    fn bearer_key_parser_accepts_only_issued_key_shape() {
        let valid = format!("myi_{}", "a".repeat(43));
        let mut headers = HeaderMap::new();
        headers.insert(
            header::AUTHORIZATION,
            format!("Bearer {valid}").parse().unwrap(),
        );
        assert_eq!(api_key_token(&headers).unwrap(), valid);

        headers.insert(header::AUTHORIZATION, "Bearer myi_short".parse().unwrap());
        assert!(api_key_token(&headers).is_err());
        headers.insert(
            header::AUTHORIZATION,
            "Basic myi_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
                .parse()
                .unwrap(),
        );
        assert!(api_key_token(&headers).is_err());
    }
}
