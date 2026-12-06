//! Registry dokumen ber-QR (ADR-0010-b) terhadap Postgres nyata. Butuh TEST_DATABASE_URL.

use std::sync::Mutex;

use axum::Router;
use axum::body::Body;
use axum::http::{Request, StatusCode, header};
use http_body_util::BodyExt;
use security_edge::crypto::hash_password;
use security_edge::{AppState, Config, router};
use serde_json::{Value, json};
use sqlx::PgPool;
use tower::ServiceExt;
use uuid::Uuid;

const PASSWORD: &str = "kata-sandi-uji-panjang";
const SEED: &str = "BwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwc=";

struct Ctx {
    app: Router,
    pool: PgPool,
    users: Mutex<Vec<Uuid>>,
}

struct Staff {
    cookie: String,
}

fn app_for(pool: &PgPool, url: &str, seed: &str, key_id: &str) -> Router {
    let secret = "s".repeat(48);
    let cfg = Config::from_lookup(|k| match k {
        "SESSION_SECRET" => Some(secret.clone()),
        "DATABASE_URL" => Some(url.to_owned()),
        "QR_SIGNING_KEY" => Some(seed.to_owned()),
        "QR_SIGNING_KEY_ID" => Some(key_id.to_owned()),
        "FACILITY_NAME" => Some("RS Uji".into()),
        "INTERNAL_AUTH_SECRET" => Some("i".repeat(40)),
        _ => None,
    })
    .unwrap();
    router(AppState::new(pool.clone(), &cfg).unwrap())
}

async fn setup() -> Option<Ctx> {
    let url = std::env::var("TEST_DATABASE_URL")
        .ok()
        .filter(|s| !s.is_empty())?;
    let pool = PgPool::connect(&url).await.unwrap();
    Some(Ctx {
        app: app_for(&pool, &url, SEED, "uji"),
        pool,
        users: Mutex::new(Vec::new()),
    })
}

fn sha() -> String {
    format!("{:064x}", Uuid::new_v4().as_u128())
}

fn doc_number() -> String {
    format!("UJI/{}", Uuid::new_v4().simple())
}

async fn send(app: &Router, req: Request<Body>) -> (StatusCode, Value) {
    let res = app.clone().oneshot(req).await.unwrap();
    let status = res.status();
    let bytes = res.into_body().collect().await.unwrap().to_bytes();
    (
        status,
        serde_json::from_slice(&bytes).unwrap_or(Value::Null),
    )
}

impl Ctx {
    async fn staff(&self, role: &str) -> Staff {
        let username = format!("uji.{}", &Uuid::new_v4().simple().to_string()[..12]);
        let id: Uuid = sqlx::query_scalar(
            "INSERT INTO staff_users (username, full_name, password_hash, role_id) \
             SELECT $1, 'Staf Uji', $2, id FROM roles WHERE code = $3 RETURNING id",
        )
        .bind(&username)
        .bind(hash_password(PASSWORD).unwrap())
        .bind(role)
        .fetch_one(&self.pool)
        .await
        .unwrap();
        self.users.lock().unwrap().push(id);
        let req = Request::post("/auth/login")
            .header(header::CONTENT_TYPE, "application/json")
            .body(Body::from(
                json!({ "username": username, "password": PASSWORD }).to_string(),
            ))
            .unwrap();
        let res = self.app.clone().oneshot(req).await.unwrap();
        assert_eq!(res.status(), StatusCode::OK, "login {role}");
        let set_cookie = res.headers()[header::SET_COOKIE].to_str().unwrap();
        Staff {
            cookie: set_cookie.split(';').next().unwrap().to_owned(),
        }
    }

    async fn post(&self, path: &str, who: &Staff, body: Value) -> (StatusCode, Value) {
        let req = Request::post(path)
            .header(header::COOKIE, &who.cookie)
            .header(header::CONTENT_TYPE, "application/json")
            .body(Body::from(body.to_string()))
            .unwrap();
        send(&self.app, req).await
    }

    async fn verify(&self, token: &str) -> (StatusCode, Value) {
        verify_with(&self.app, token).await
    }

    async fn cleanup(self) {
        let ids = self.users.lock().unwrap().clone();
        sqlx::query(
            "DELETE FROM document_registry WHERE issued_by = ANY($1) OR revoked_by = ANY($1)",
        )
        .bind(&ids)
        .execute(&self.pool)
        .await
        .unwrap();
        sqlx::query("DELETE FROM staff_users WHERE id = ANY($1)")
            .bind(&ids)
            .execute(&self.pool)
            .await
            .unwrap();
    }
}

async fn verify_with(app: &Router, token: &str) -> (StatusCode, Value) {
    let req = Request::get(format!("/v/{token}"))
        .body(Body::empty())
        .unwrap();
    send(app, req).await
}

fn issue_body(number: &str) -> Value {
    json!({ "doc_type": "surat_sakit", "doc_number": number, "content_sha256": sha() })
}

#[tokio::test]
async fn issue_verify_revoke_lifecycle() {
    let Some(ctx) = setup().await else { return };
    let dokter = ctx.staff("dokter").await;
    let admin = ctx.staff("super_admin").await;
    let number = doc_number();

    let (status, issued) = ctx.post("/documents", &dokter, issue_body(&number)).await;
    assert_eq!(status, StatusCode::CREATED);
    let token = issued["token"].as_str().unwrap().to_owned();
    let id = issued["id"].as_str().unwrap().to_owned();
    assert_eq!(
        issued["verify_url"],
        format!("https://myitaru.my.id/v/{token}")
    );

    let (status, v) = ctx.verify(&token).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(v["status"], "valid");
    assert_eq!(v["doc_number"], number.as_str());
    assert_eq!(v["facility_name"], "RS Uji");
    // Hanya field minimal (owner 2026-12-05).
    let mut keys: Vec<_> = v.as_object().unwrap().keys().cloned().collect();
    keys.sort();
    assert_eq!(
        keys,
        [
            "doc_number",
            "doc_type",
            "facility_name",
            "issued_at",
            "status"
        ]
    );

    // Nomor sama untuk jenis sama → 409.
    let (status, _) = ctx.post("/documents", &dokter, issue_body(&number)).await;
    assert_eq!(status, StatusCode::CONFLICT);

    // Dokter tidak boleh mencabut.
    let path = format!("/documents/{id}/revoke");
    let (status, _) = ctx.post(&path, &dokter, json!({ "reason": "x" })).await;
    assert_eq!(status, StatusCode::FORBIDDEN);

    let (status, _) = ctx.post(&path, &admin, json!({ "reason": "  " })).await;
    assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);
    let (status, _) = ctx
        .post(&path, &admin, json!({ "reason": "salah cetak" }))
        .await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    let (status, _) = ctx.post(&path, &admin, json!({ "reason": "lagi" })).await;
    assert_eq!(status, StatusCode::CONFLICT);

    let (status, v) = ctx.verify(&token).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(v["status"], "revoked");
    assert!(v["revoked_at"].is_string());

    let actions: Vec<String> = sqlx::query_scalar(
        "SELECT action FROM audit_events WHERE resource_type = 'document' AND resource_id = $1 \
         ORDER BY id",
    )
    .bind(&id)
    .fetch_all(&ctx.pool)
    .await
    .unwrap();
    assert_eq!(actions, ["document.issue", "document.revoke"]);
    ctx.cleanup().await;
}

#[tokio::test]
async fn tampered_forged_and_unknown_tokens_are_invalid() {
    let Some(ctx) = setup().await else { return };
    let dokter = ctx.staff("dokter").await;
    let (_, issued) = ctx
        .post("/documents", &dokter, issue_body(&doc_number()))
        .await;
    let token = issued["token"].as_str().unwrap().to_owned();

    // Ubah satu karakter di bagian tanda tangan.
    let mut chars: Vec<char> = token.chars().collect();
    let last = chars.len() - 5;
    chars[last] = if chars[last] == 'A' { 'B' } else { 'A' };
    let tampered: String = chars.into_iter().collect();

    // Server dengan kunci lain (key_id sama) menolak token asli: kunci menentukan keaslian.
    let url = std::env::var("TEST_DATABASE_URL").unwrap();
    let forger_seed = "CAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAg=";
    let forger = app_for(&ctx.pool, &url, forger_seed, "uji");
    let (status, v) = verify_with(&forger, &token).await;
    assert_eq!(
        status,
        StatusCode::NOT_FOUND,
        "kunci lain tidak boleh memvalidasi"
    );
    assert_eq!(v["status"], "invalid");

    for bad in [tampered.as_str(), "bukan-token", &"A".repeat(107)] {
        let (status, v) = ctx.verify(bad).await;
        assert_eq!(status, StatusCode::NOT_FOUND, "{bad}");
        assert_eq!(v, json!({ "status": "invalid" }));
    }
    ctx.cleanup().await;
}

#[tokio::test]
async fn issue_requires_permission_and_valid_input() {
    let Some(ctx) = setup().await else { return };
    let perawat = ctx.staff("perawat_bidan").await;
    let kasir = ctx.staff("kasir").await;

    let (status, _) = ctx
        .post("/documents", &perawat, issue_body(&doc_number()))
        .await;
    assert_eq!(status, StatusCode::FORBIDDEN);

    for (body, code) in [
        (
            json!({ "doc_type": "Kwitansi", "doc_number": "1", "content_sha256": sha() }),
            "INVALID_DOC_TYPE",
        ),
        (
            json!({ "doc_type": "kwitansi", "doc_number": " ", "content_sha256": sha() }),
            "INVALID_DOC_NUMBER",
        ),
        (
            json!({ "doc_type": "kwitansi", "doc_number": "1", "content_sha256": "abc" }),
            "INVALID_CONTENT_HASH",
        ),
    ] {
        let (status, v) = ctx.post("/documents", &kasir, body).await;
        assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);
        assert_eq!(v["error"]["code"], code);
    }

    // Tanpa sesi → 401.
    let req = Request::post("/documents")
        .header(header::CONTENT_TYPE, "application/json")
        .body(Body::from(issue_body(&doc_number()).to_string()))
        .unwrap();
    assert_eq!(send(&ctx.app, req).await.0, StatusCode::UNAUTHORIZED);
    ctx.cleanup().await;
}
