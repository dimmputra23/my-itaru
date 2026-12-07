//! Gateway `/api/*` (ADR-0013) dengan core-api tiruan lokal. Butuh TEST_DATABASE_URL (login).

use std::sync::{Arc, Mutex};

use axum::Router;
use axum::body::{Body, Bytes};
use axum::extract::Request;
use axum::http::{HeaderMap, StatusCode, header};
use axum::response::IntoResponse;
use http_body_util::BodyExt;
use security_edge::crypto::hash_password;
use security_edge::gateway::{canonical, sign};
use security_edge::{AppState, Config, router};
use serde_json::json;
use sha2::{Digest, Sha256};
use sqlx::PgPool;
use tower::ServiceExt;
use uuid::Uuid;

const PASSWORD: &str = "kata-sandi-uji-panjang";
const SECRET: &str = "rahasia-internal-uji-rahasia-internal-uji";

/// (method, path?query, header, body) yang diterima core tiruan.
type Captured = (String, String, HeaderMap, Bytes);

#[derive(Clone, Default)]
struct Seen(Arc<Mutex<Vec<Captured>>>);

/// core-api tiruan: catat permintaan, balas JSON + header yang harus/tidak boleh diteruskan.
async fn stub_core(seen: Seen) -> String {
    let app = Router::new().fallback(move |req: Request| {
        let seen = seen.clone();
        async move {
            let (parts, body) = req.into_parts();
            let bytes = body.collect().await.unwrap().to_bytes();
            let pq = parts.uri.path_and_query().unwrap().as_str().to_owned();
            seen.0
                .lock()
                .unwrap()
                .push((parts.method.to_string(), pq, parts.headers, bytes));
            (
                StatusCode::CREATED,
                [
                    (header::CONTENT_TYPE, "application/json"),
                    (header::SET_COOKIE, "jahat=1"),
                ],
                r#"{"ok":true}"#,
            )
                .into_response()
        }
    });
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    format!("http://{addr}")
}

fn app_with(pool: &PgPool, url: &str, core: &str) -> Router {
    let secret = "s".repeat(48);
    let cfg = Config::from_lookup(|k| match k {
        "SESSION_SECRET" => Some(secret.clone()),
        "DATABASE_URL" => Some(url.to_owned()),
        "QR_SIGNING_KEY" => Some("BwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwc=".into()),
        "QR_SIGNING_KEY_ID" => Some("uji".into()),
        "FACILITY_NAME" => Some("RS Uji".into()),
        "INTERNAL_AUTH_SECRET" => Some(SECRET.into()),
        "CORE_API_URL" => Some(core.to_owned()),
        _ => None,
    })
    .unwrap();
    router(AppState::new(pool.clone(), &cfg).unwrap())
}

async fn login(app: &Router, pool: &PgPool, role: &str) -> (Uuid, String) {
    let username = format!("uji.{}", &Uuid::new_v4().simple().to_string()[..12]);
    let id: Uuid = sqlx::query_scalar(
        "INSERT INTO staff_users (username, full_name, password_hash, role_id) \
         SELECT $1, 'Staf Uji', $2, id FROM roles WHERE code = $3 RETURNING id",
    )
    .bind(&username)
    .bind(hash_password(PASSWORD).unwrap())
    .bind(role)
    .fetch_one(pool)
    .await
    .unwrap();
    let req = Request::post("/auth/login")
        .header(header::CONTENT_TYPE, "application/json")
        .body(Body::from(
            json!({ "username": username, "password": PASSWORD }).to_string(),
        ))
        .unwrap();
    let res = app.clone().oneshot(req).await.unwrap();
    assert_eq!(res.status(), StatusCode::OK);
    let cookie = res.headers()[header::SET_COOKIE]
        .to_str()
        .unwrap()
        .split(';')
        .next()
        .unwrap()
        .to_owned();
    (id, cookie)
}

async fn cleanup(pool: &PgPool, id: Uuid) {
    sqlx::query("DELETE FROM staff_users WHERE id = $1")
        .bind(id)
        .execute(pool)
        .await
        .unwrap();
}

#[tokio::test]
async fn forwards_with_signed_identity_and_strips_client_headers() {
    let Ok(url) = std::env::var("TEST_DATABASE_URL") else {
        return;
    };
    let pool = PgPool::connect(&url).await.unwrap();
    let seen = Seen::default();
    let core = stub_core(seen.clone()).await;
    let app = app_with(&pool, &url, &core);
    let (id, cookie) = login(&app, &pool, "pendaftaran_rm").await;

    let body = r#"{"full_name":"x"}"#;
    let req = Request::post("/api/v1/patients?src=uji")
        .header(header::COOKIE, &cookie)
        .header(header::CONTENT_TYPE, "application/json")
        .header("x-myitaru-user", "00000000-0000-0000-0000-000000000000")
        .header("x-myitaru-permissions", "audit.read")
        .header(header::AUTHORIZATION, "Bearer bocor")
        .body(Body::from(body))
        .unwrap();
    let res = app.clone().oneshot(req).await.unwrap();
    assert_eq!(res.status(), StatusCode::CREATED);
    assert!(res.headers().get(header::SET_COOKIE).is_none());
    assert_eq!(res.headers()[header::CONTENT_TYPE], "application/json");
    let out = res.into_body().collect().await.unwrap().to_bytes();
    assert_eq!(&out[..], br#"{"ok":true}"#);

    let (method, pq, h, got_body) = seen.0.lock().unwrap().pop().unwrap();
    assert_eq!(
        (method.as_str(), pq.as_str()),
        ("POST", "/api/v1/patients?src=uji")
    );
    assert_eq!(&got_body[..], body.as_bytes());
    assert!(h.get(header::COOKIE).is_none());
    assert!(h.get(header::AUTHORIZATION).is_none());
    let get = |k: &str| h[k].to_str().unwrap().to_owned();
    assert_eq!(get("x-myitaru-user"), id.to_string());
    let perms = get("x-myitaru-permissions");
    assert!(perms.split(',').any(|p| p == "patient.register"));
    assert!(!perms.split(',').any(|p| p == "audit.read"));
    let expected = sign(
        SECRET.as_bytes(),
        &canonical(
            "POST",
            &pq,
            get("x-myitaru-timestamp").parse().unwrap(),
            &get("x-myitaru-user"),
            &get("x-myitaru-session"),
            &perms,
            body.as_bytes(),
        ),
    );
    assert_eq!(get("x-myitaru-signature"), expected);
    cleanup(&pool, id).await;
}

#[tokio::test]
async fn api_key_forwards_only_its_scoped_permissions() {
    let Ok(url) = std::env::var("TEST_DATABASE_URL") else {
        return;
    };
    let pool = PgPool::connect(&url).await.unwrap();
    let seen = Seen::default();
    let core = stub_core(seen.clone()).await;
    let app = app_with(&pool, &url, &core);
    let (owner_id, _) = login(&app, &pool, "pendaftaran_rm").await;
    let token = format!("myi_{}", "a".repeat(43));
    let key_id = Uuid::new_v4();
    let digest = Sha256::digest(token.as_bytes());
    sqlx::query(
        "INSERT INTO api_keys (id, name, key_prefix, key_hash, permissions, created_by) \
         VALUES ($1, 'gateway test', $2, $3, $4, $5)",
    )
    .bind(key_id)
    .bind(&token[..12])
    .bind(&digest[..])
    .bind(vec!["patient.register".to_owned()])
    .bind(owner_id)
    .execute(&pool)
    .await
    .unwrap();

    let req = Request::get("/api/v1/patients")
        .header(header::AUTHORIZATION, format!("Bearer {token}"))
        .body(Body::empty())
        .unwrap();
    let res = app.clone().oneshot(req).await.unwrap();
    assert_eq!(res.status(), StatusCode::CREATED);
    let (_, _, headers, _) = seen.0.lock().unwrap().pop().unwrap();
    assert_eq!(headers["x-myitaru-session"], key_id.to_string());
    assert_eq!(headers["x-myitaru-permissions"], "patient.register");
    assert!(headers.get(header::AUTHORIZATION).is_none());

    let invalid = format!("myi_{}", "b".repeat(43));
    let req = Request::get("/api/v1/patients")
        .header(header::AUTHORIZATION, format!("Bearer {invalid}"))
        .body(Body::empty())
        .unwrap();
    assert_eq!(
        app.oneshot(req).await.unwrap().status(),
        StatusCode::UNAUTHORIZED
    );
    assert!(seen.0.lock().unwrap().is_empty());

    sqlx::query("DELETE FROM api_keys WHERE id = $1")
        .bind(key_id)
        .execute(&pool)
        .await
        .unwrap();
    cleanup(&pool, owner_id).await;
}

#[tokio::test]
async fn unauthenticated_never_reaches_core() {
    let Ok(url) = std::env::var("TEST_DATABASE_URL") else {
        return;
    };
    let pool = PgPool::connect(&url).await.unwrap();
    let seen = Seen::default();
    let core = stub_core(seen.clone()).await;
    let app = app_with(&pool, &url, &core);
    let req = Request::get("/api/v1/patients")
        .header("x-myitaru-user", "palsu")
        .body(Body::empty())
        .unwrap();
    let res = app.oneshot(req).await.unwrap();
    assert_eq!(res.status(), StatusCode::UNAUTHORIZED);
    assert!(seen.0.lock().unwrap().is_empty());
}

#[tokio::test]
async fn core_down_is_503() {
    let Ok(url) = std::env::var("TEST_DATABASE_URL") else {
        return;
    };
    let pool = PgPool::connect(&url).await.unwrap();
    // Port yang baru dilepas: hampir pasti tidak ada yang mendengar.
    let free = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let core = format!("http://{}", free.local_addr().unwrap());
    drop(free);
    let app = app_with(&pool, &url, &core);
    let (id, cookie) = login(&app, &pool, "dokter").await;
    let req = Request::get("/api/v1/patients")
        .header(header::COOKIE, &cookie)
        .body(Body::empty())
        .unwrap();
    let res = app.oneshot(req).await.unwrap();
    assert_eq!(res.status(), StatusCode::SERVICE_UNAVAILABLE);
    cleanup(&pool, id).await;
}
