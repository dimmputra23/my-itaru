//! Alur auth terhadap Postgres nyata. Butuh TEST_DATABASE_URL yang sudah `alembic upgrade head`.

use axum::Router;
use axum::body::Body;
use axum::http::{Request, StatusCode, header};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use http_body_util::BodyExt;
use security_edge::auth::{COOKIE_NAME, MAX_FAILED_LOGINS};
use security_edge::crypto::hash_password;
use security_edge::{AppState, Config, router};
use serde_json::{Value, json};
use sqlx::PgPool;
use tower::ServiceExt;
use uuid::Uuid;

const PASSWORD: &str = "kata-sandi-uji-panjang";

struct Ctx {
    app: Router,
    pool: PgPool,
    username: String,
    role_id: Uuid,
}

async fn setup() -> Option<Ctx> {
    let url = std::env::var("TEST_DATABASE_URL")
        .ok()
        .filter(|s| !s.is_empty())?;
    let secret = "s".repeat(48);
    let cfg = Config::from_lookup(|k| match k {
        "SESSION_SECRET" => Some(secret.clone()),
        "DATABASE_URL" => Some(url.clone()),
        "QR_SIGNING_KEY" => Some("BwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwc=".into()),
        "QR_SIGNING_KEY_ID" => Some("uji".into()),
        "FACILITY_NAME" => Some("RS Uji".into()),
        "INTERNAL_AUTH_SECRET" => Some("i".repeat(40)),
        _ => None,
    })
    .unwrap();
    let pool = PgPool::connect(cfg.database_url()).await.unwrap();

    let tag = Uuid::new_v4().simple().to_string();
    let role_id: Uuid =
        sqlx::query_scalar("INSERT INTO roles (code, name) VALUES ($1, $1) RETURNING id")
            .bind(format!("uji_{}", &tag[..12]))
            .fetch_one(&pool)
            .await
            .unwrap();
    let username = format!("Staf.{}", &tag[..12]);
    sqlx::query(
        "INSERT INTO staff_users (username, full_name, password_hash, role_id) VALUES ($1, 'Staf Uji', $2, $3)",
    )
    .bind(&username)
    .bind(hash_password(PASSWORD).unwrap())
    .bind(role_id)
    .execute(&pool)
    .await
    .unwrap();

    let app = router(AppState::new(pool.clone(), &cfg).unwrap());
    Some(Ctx {
        app,
        pool,
        username,
        role_id,
    })
}

impl Ctx {
    async fn cleanup(self) {
        sqlx::query("DELETE FROM staff_users WHERE role_id = $1")
            .bind(self.role_id)
            .execute(&self.pool)
            .await
            .unwrap();
        sqlx::query("DELETE FROM roles WHERE id = $1")
            .bind(self.role_id)
            .execute(&self.pool)
            .await
            .unwrap();
    }

    async fn login(&self, username: &str, password: &str) -> (StatusCode, Option<String>, Value) {
        let req = Request::post("/auth/login")
            .header(header::CONTENT_TYPE, "application/json")
            .body(Body::from(
                json!({ "username": username, "password": password }).to_string(),
            ))
            .unwrap();
        let res = self.app.clone().oneshot(req).await.unwrap();
        let status = res.status();
        let cookie = res
            .headers()
            .get(header::SET_COOKIE)
            .map(|v| v.to_str().unwrap().to_owned());
        (status, cookie, body_json(res).await)
    }

    async fn call(&self, method: &str, path: &str, cookie: Option<&str>) -> (StatusCode, Value) {
        let mut req = Request::builder().method(method).uri(path);
        if let Some(c) = cookie {
            req = req.header(header::COOKIE, c);
        }
        let res = self
            .app
            .clone()
            .oneshot(req.body(Body::empty()).unwrap())
            .await
            .unwrap();
        let status = res.status();
        (status, body_json(res).await)
    }
}

async fn body_json(res: axum::response::Response) -> Value {
    let bytes = res.into_body().collect().await.unwrap().to_bytes();
    serde_json::from_slice(&bytes).unwrap_or(Value::Null)
}

fn cookie_pair(set_cookie: &str) -> String {
    set_cookie.split(';').next().unwrap().to_owned()
}

#[tokio::test]
async fn login_me_logout_roundtrip() {
    let Some(ctx) = setup().await else { return };

    // Username tidak peka huruf besar/kecil.
    let (status, set_cookie, body) = ctx.login(&ctx.username.to_lowercase(), PASSWORD).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["user"]["username"], ctx.username.as_str());
    assert!(body["user"].get("password_hash").is_none());
    let set_cookie = set_cookie.expect("Set-Cookie");
    for flag in ["HttpOnly", "Secure", "SameSite=Strict"] {
        assert!(set_cookie.contains(flag));
    }
    let cookie = cookie_pair(&set_cookie);
    assert!(cookie.starts_with(&format!("{COOKIE_NAME}=")));

    // Token mentah tidak tersimpan di DB: yang tersimpan hanya HMAC-nya.
    let raw = cookie.split_once('=').unwrap().1;
    let raw_bytes = URL_SAFE_NO_PAD.decode(raw).unwrap();
    let (sessions, raw_stored): (i64, i64) = sqlx::query_as(
        "SELECT count(*), count(*) FILTER (WHERE s.token_hash = $2)          FROM active_sessions s JOIN staff_users u ON u.id = s.user_id WHERE u.role_id = $1",
    )
    .bind(ctx.role_id)
    .bind(&raw_bytes)
    .fetch_one(&ctx.pool)
    .await
    .unwrap();
    assert_eq!((sessions, raw_stored), (1, 0));

    let (status, body) = ctx.call("GET", "/auth/me", Some(&cookie)).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["user"]["full_name"], "Staf Uji");

    let (status, _) = ctx.call("POST", "/auth/logout", Some(&cookie)).await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    let (status, body) = ctx.call("GET", "/auth/me", Some(&cookie)).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    assert_eq!(body["error"]["code"], "UNAUTHENTICATED");

    ctx.cleanup().await;
}

#[tokio::test]
async fn unknown_user_and_wrong_password_look_identical() {
    let Some(ctx) = setup().await else { return };
    let (s1, c1, b1) = ctx.login("tidak.ada.siapa.pun", PASSWORD).await;
    let (s2, c2, b2) = ctx.login(&ctx.username, "salah").await;
    assert_eq!(
        (s1, s2),
        (StatusCode::UNAUTHORIZED, StatusCode::UNAUTHORIZED)
    );
    assert_eq!(b1, b2);
    assert!(c1.is_none() && c2.is_none());
    ctx.cleanup().await;
}

#[tokio::test]
async fn account_locks_after_max_failures_even_with_correct_password() {
    let Some(ctx) = setup().await else { return };
    for _ in 0..MAX_FAILED_LOGINS {
        let (status, _, _) = ctx.login(&ctx.username, "salah").await;
        assert_eq!(status, StatusCode::UNAUTHORIZED);
    }
    let (status, cookie, _) = ctx.login(&ctx.username, PASSWORD).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    assert!(cookie.is_none());

    // Kunci yang sudah lewat membuka akun kembali.
    sqlx::query(
        "UPDATE staff_users SET locked_until = now() - interval '1 second' WHERE role_id = $1",
    )
    .bind(ctx.role_id)
    .execute(&ctx.pool)
    .await
    .unwrap();
    let (status, _, _) = ctx.login(&ctx.username, PASSWORD).await;
    assert_eq!(status, StatusCode::OK);
    ctx.cleanup().await;
}

#[tokio::test]
async fn forged_or_missing_cookie_is_rejected() {
    let Some(ctx) = setup().await else { return };
    let (status, _) = ctx.call("GET", "/auth/me", None).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    let forged = format!("{COOKIE_NAME}=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA");
    let (status, _) = ctx.call("GET", "/auth/me", Some(&forged)).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    ctx.cleanup().await;
}

#[tokio::test]
async fn inactive_user_cannot_login() {
    let Some(ctx) = setup().await else { return };
    sqlx::query("UPDATE staff_users SET is_active = false WHERE role_id = $1")
        .bind(ctx.role_id)
        .execute(&ctx.pool)
        .await
        .unwrap();
    let (status, _, _) = ctx.login(&ctx.username, PASSWORD).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    ctx.cleanup().await;
}
