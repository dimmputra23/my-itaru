//! OTP & sesi portal pasien (ADR-0036) terhadap Postgres nyata dan WA gateway tiruan lokal.
//! Butuh TEST_DATABASE_URL yang sudah `alembic upgrade head`; kalau kosong di-skip.

use std::sync::atomic::{AtomicU16, Ordering};
use std::sync::{Arc, Mutex};

use axum::Router;
use axum::body::Body;
use axum::http::{HeaderMap, Request, StatusCode, header};
use axum::response::IntoResponse;
use axum::routing::post;
use http_body_util::BodyExt;
use security_edge::auth::COOKIE_NAME;
use security_edge::portal::{OTP_MAX_ATTEMPTS, OTP_MAX_PER_WINDOW, PATIENT_COOKIE};
use security_edge::{AppState, Config, router};
use serde_json::{Value, json};
use sqlx::PgPool;
use tower::ServiceExt;
use uuid::Uuid;

const WA_TOKEN: &str = "token-wa-uji";
const PHONE: &str = "081234567890";
const BIRTH: &str = "1990-05-17";

#[derive(Clone, Default)]
struct Wa {
    sent: Arc<Mutex<Vec<Value>>>,
    /// 0 = balas 200 sent.
    fail_status: Arc<AtomicU16>,
}

impl Wa {
    fn last_code(&self) -> String {
        let sent = self.sent.lock().unwrap();
        let msg = sent.last().expect("pesan WA")["message"].as_str().unwrap();
        let start = msg.find(": ").unwrap() + 2;
        msg[start..start + 6].to_owned()
    }
    fn count(&self) -> usize {
        self.sent.lock().unwrap().len()
    }
}

async fn stub_wa(wa: Wa) -> String {
    let app = Router::new().route(
        "/api/v1/messages",
        post(move |headers: HeaderMap, body: String| {
            let wa = wa.clone();
            async move {
                let auth = headers
                    .get(header::AUTHORIZATION)
                    .unwrap()
                    .to_str()
                    .unwrap();
                assert_eq!(auth, format!("Bearer {WA_TOKEN}"));
                let fail = wa.fail_status.load(Ordering::SeqCst);
                if fail != 0 {
                    return StatusCode::from_u16(fail).unwrap().into_response();
                }
                wa.sent
                    .lock()
                    .unwrap()
                    .push(serde_json::from_str(&body).unwrap());
                axum::Json(json!({ "status": "sent", "message_id": "m1" })).into_response()
            }
        }),
    );
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    format!("http://{addr}")
}

struct Ctx {
    app: Router,
    pool: PgPool,
    wa: Wa,
    mrn: String,
    account_id: Uuid,
    patient_id: Uuid,
    role_id: Uuid,
}

fn app_with(pool: &PgPool, url: &str, wa_url: Option<&str>) -> Router {
    let cfg = Config::from_lookup(|k| match k {
        "SESSION_SECRET" => Some("s".repeat(48)),
        "DATABASE_URL" => Some(url.to_owned()),
        "QR_SIGNING_KEY" => Some("BwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwc=".into()),
        "QR_SIGNING_KEY_ID" => Some("uji".into()),
        "FACILITY_NAME" => Some("RS Uji".into()),
        "INTERNAL_AUTH_SECRET" => Some("i".repeat(40)),
        "WA_GATEWAY_URL" => wa_url.map(str::to_owned),
        "WA_GATEWAY_TOKEN" => wa_url.map(|_| WA_TOKEN.to_owned()),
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
    let tag = Uuid::new_v4().simple().to_string();
    let role_id = sqlx::query_scalar!(
        "INSERT INTO roles (code, name) VALUES ($1, $1) RETURNING id",
        format!("uji_{}", &tag[..12])
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    let staff_id = sqlx::query_scalar!(
        "INSERT INTO staff_users (username, full_name, password_hash, role_id) \
         VALUES ($1, 'Staf Uji', '$argon2id$tidak-dipakai', $2) RETURNING id",
        format!("staf.{}", &tag[..12]),
        role_id
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    let patient = sqlx::query!(
        "INSERT INTO patients (full_name, birth_date, sex, phone, created_by) \
         VALUES ('Pasien Uji', $1::text::date, 'female', $2, $3) RETURNING id, mrn",
        BIRTH,
        PHONE,
        staff_id
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    let account_id = sqlx::query_scalar!(
        "INSERT INTO patient_accounts (patient_id, card_token, verified_by) \
         VALUES ($1, $2, $3) RETURNING id",
        patient.id,
        tag,
        staff_id
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    let wa = Wa::default();
    let wa_url = stub_wa(wa.clone()).await;
    Some(Ctx {
        app: app_with(&pool, &url, Some(&wa_url)),
        pool,
        wa,
        mrn: patient.mrn,
        account_id,
        patient_id: patient.id,
        role_id,
    })
}

impl Ctx {
    async fn cleanup(self) {
        let p = &self.pool;
        sqlx::query!(
            "DELETE FROM patient_accounts WHERE id = $1",
            self.account_id
        )
        .execute(p)
        .await
        .unwrap();
        sqlx::query!("DELETE FROM patients WHERE id = $1", self.patient_id)
            .execute(p)
            .await
            .unwrap();
        sqlx::query!("DELETE FROM staff_users WHERE role_id = $1", self.role_id)
            .execute(p)
            .await
            .unwrap();
        sqlx::query!("DELETE FROM roles WHERE id = $1", self.role_id)
            .execute(p)
            .await
            .unwrap();
    }

    async fn send(
        &self,
        method: &str,
        path: &str,
        cookie: Option<&str>,
        body: Option<Value>,
    ) -> (StatusCode, Option<String>, Value) {
        let mut req = Request::builder().method(method).uri(path);
        if let Some(c) = cookie {
            req = req.header(header::COOKIE, c);
        }
        let body = match body {
            Some(b) => {
                req = req.header(header::CONTENT_TYPE, "application/json");
                Body::from(b.to_string())
            }
            None => Body::empty(),
        };
        let res = self
            .app
            .clone()
            .oneshot(req.body(body).unwrap())
            .await
            .unwrap();
        let status = res.status();
        let set_cookie = res
            .headers()
            .get(header::SET_COOKIE)
            .map(|v| v.to_str().unwrap().split(';').next().unwrap().to_owned());
        let bytes = res.into_body().collect().await.unwrap().to_bytes();
        (
            status,
            set_cookie,
            serde_json::from_slice(&bytes).unwrap_or(Value::Null),
        )
    }

    async fn request_otp(&self, birth: &str) -> (StatusCode, Value) {
        let (s, _, b) = self
            .send(
                "POST",
                "/portal/auth/otp",
                None,
                Some(json!({ "medical_record_no": self.mrn, "birth_date": birth })),
            )
            .await;
        (s, b)
    }

    async fn verify(&self, challenge: &Value, code: &str) -> (StatusCode, Option<String>, Value) {
        self.send(
            "POST",
            "/portal/auth/verify",
            None,
            Some(json!({ "challenge_id": challenge, "code": code })),
        )
        .await
    }

    async fn audit_rows(&self) -> Vec<(String, Value)> {
        sqlx::query!(
            "SELECT action, details FROM audit_events \
             WHERE actor_kind = 'patient' AND actor_user_id = $1 ORDER BY id",
            self.account_id
        )
        .fetch_all(&self.pool)
        .await
        .unwrap()
        .into_iter()
        .map(|r| (r.action, r.details))
        .collect()
    }
}

fn wrong(code: &str) -> String {
    format!("{:06}", (code.parse::<u32>().unwrap() + 1) % 1_000_000)
}

#[tokio::test]
async fn otp_login_me_logout_roundtrip() {
    let Some(ctx) = setup().await else { return };

    let (status, body) = ctx.request_otp(BIRTH).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    assert_eq!(ctx.wa.count(), 1);
    let sent = ctx.wa.sent.lock().unwrap()[0].clone();
    assert_eq!(sent["recipient"], PHONE);
    assert_eq!(sent["idempotency_key"], body["challenge_id"]);
    let code = ctx.wa.last_code();

    // Kode tidak tersimpan mentah.
    let stored: Vec<u8> = sqlx::query_scalar!(
        "SELECT code_hash FROM patient_otp_challenges WHERE account_id = $1",
        ctx.account_id
    )
    .fetch_one(&ctx.pool)
    .await
    .unwrap();
    assert_eq!(stored.len(), 32);
    assert_ne!(&stored[..6], code.as_bytes());

    let (status, _, err) = ctx.verify(&body["challenge_id"], &wrong(&code)).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    assert_eq!(err["error"]["code"], "INVALID_OTP");

    let (status, cookie, me) = ctx.verify(&body["challenge_id"], &code).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(me["patient"]["account_id"], ctx.account_id.to_string());
    let cookie = cookie.unwrap();
    assert!(cookie.starts_with(&format!("{PATIENT_COOKIE}=")));

    // Kode sekali pakai.
    let (status, _, _) = ctx.verify(&body["challenge_id"], &code).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    let (status, _, me) = ctx
        .send("GET", "/portal/auth/me", Some(&cookie), None)
        .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(me["patient"]["patient_id"], ctx.patient_id.to_string());

    // Sesi pasien tidak berlaku di jalur staf, dan sebaliknya nama cookie staf tidak diterima portal.
    let (status, _, _) = ctx.send("GET", "/auth/me", Some(&cookie), None).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    let as_staff = cookie.replacen(PATIENT_COOKIE, COOKIE_NAME, 1);
    let (status, _, _) = ctx.send("GET", "/auth/me", Some(&as_staff), None).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    let (status, _, _) = ctx
        .send("GET", "/portal/auth/me", Some(&as_staff), None)
        .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    let (status, _, _) = ctx
        .send("POST", "/portal/auth/logout", Some(&cookie), None)
        .await;
    assert_eq!(status, StatusCode::NO_CONTENT);
    let (status, _, _) = ctx
        .send("GET", "/portal/auth/me", Some(&cookie), None)
        .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    // Audit: hanya ID/kode, tanpa nomor HP, No. RM, atau kode OTP.
    let rows = ctx.audit_rows().await;
    let actions: Vec<_> = rows.iter().map(|(a, _)| a.as_str()).collect();
    for a in [
        "portal.otp.request",
        "portal.login.failure",
        "portal.login.success",
        "portal.logout",
    ] {
        assert!(actions.contains(&a), "{a} tidak teraudit");
    }
    let dump = format!("{rows:?}");
    for secret in [PHONE, ctx.mrn.as_str(), code.as_str(), BIRTH] {
        assert!(!dump.contains(secret));
    }
    ctx.cleanup().await;
}

#[tokio::test]
async fn mismatch_rate_limit_and_attempts() {
    let Some(ctx) = setup().await else { return };

    // Tanggal lahir salah: jawaban sama (202), tanpa pesan WA.
    let (status, body) = ctx.request_otp("1990-05-18").await;
    assert_eq!(status, StatusCode::ACCEPTED);
    assert!(body["challenge_id"].is_string());
    assert_eq!(ctx.wa.count(), 0);

    // Habis percobaan: kode benar pun ditolak.
    let (_, body) = ctx.request_otp(BIRTH).await;
    let code = ctx.wa.last_code();
    for _ in 0..OTP_MAX_ATTEMPTS {
        let (status, _, _) = ctx.verify(&body["challenge_id"], &wrong(&code)).await;
        assert_eq!(status, StatusCode::UNAUTHORIZED);
    }
    let (status, _, _) = ctx.verify(&body["challenge_id"], &code).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    // Kode baru menggugurkan kode lama.
    let (_, first) = ctx.request_otp(BIRTH).await;
    let old = ctx.wa.last_code();
    let (_, _second) = ctx.request_otp(BIRTH).await;
    let (status, _, _) = ctx.verify(&first["challenge_id"], &old).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    // Batas per jendela: permintaan berikutnya tetap 202 tetapi tidak mengirim WA.
    let before = ctx.wa.count();
    assert_eq!(before as i64, OTP_MAX_PER_WINDOW);
    let (status, _) = ctx.request_otp(BIRTH).await;
    assert_eq!(status, StatusCode::ACCEPTED);
    assert_eq!(ctx.wa.count(), before);
    ctx.cleanup().await;
}

#[tokio::test]
async fn wa_failures_are_honest() {
    let Some(ctx) = setup().await else { return };

    // Tanpa WA_GATEWAY_URL/TOKEN: 503, bukan sukses palsu.
    let url = std::env::var("TEST_DATABASE_URL").unwrap();
    let bare = app_with(&ctx.pool, &url, None);
    let req = Request::post("/portal/auth/otp")
        .header(header::CONTENT_TYPE, "application/json")
        .body(Body::from(
            json!({ "medical_record_no": ctx.mrn, "birth_date": BIRTH }).to_string(),
        ))
        .unwrap();
    let res = bare.oneshot(req).await.unwrap();
    assert_eq!(res.status(), StatusCode::SERVICE_UNAVAILABLE);

    // Sidecar belum dikonfigurasi di Laravel → 503; error lain → 502. Tantangan gugur.
    ctx.wa.fail_status.store(503, Ordering::SeqCst);
    let (status, _) = ctx.request_otp(BIRTH).await;
    assert_eq!(status, StatusCode::SERVICE_UNAVAILABLE);
    ctx.wa.fail_status.store(500, Ordering::SeqCst);
    let (status, body) = ctx.request_otp(BIRTH).await;
    assert_eq!(status, StatusCode::BAD_GATEWAY);
    assert_eq!(body["error"]["code"], "WA_GATEWAY_REJECTED");
    let open = sqlx::query_scalar!(
        "SELECT count(*) AS \"n!\" FROM patient_otp_challenges \
         WHERE account_id = $1 AND consumed_at IS NULL",
        ctx.account_id
    )
    .fetch_one(&ctx.pool)
    .await
    .unwrap();
    assert_eq!(open, 0);

    // No. RM tidak valid ditolak sebelum menyentuh DB.
    let (status, _, _) = ctx
        .send(
            "POST",
            "/portal/auth/otp",
            None,
            Some(json!({ "medical_record_no": "12", "birth_date": BIRTH })),
        )
        .await;
    assert_eq!(status, StatusCode::UNPROCESSABLE_ENTITY);
    ctx.cleanup().await;
}
