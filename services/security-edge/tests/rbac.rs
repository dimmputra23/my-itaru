//! RBAC terhadap Postgres nyata (peran hasil seed Alembic). Butuh TEST_DATABASE_URL.

use std::collections::BTreeSet;
use std::sync::Mutex;

use axum::Router;
use axum::body::Body;
use axum::http::{Request, StatusCode, header};
use http_body_util::BodyExt;
use security_edge::bootstrap::{BootstrapError, create_first_admin};
use security_edge::crypto::hash_password;
use security_edge::{AppState, Config, router};
use serde_json::{Value, json};
use sqlx::PgPool;
use tower::ServiceExt;
use uuid::Uuid;

const PASSWORD: &str = "kata-sandi-uji-panjang";
const ROLES: [&str; 14] = [
    "super_admin",
    "dokter",
    "perawat_bidan",
    "apoteker",
    "analis_penunjang",
    "pendaftaran_rm",
    "kasir",
    "validator_sppk",
    "validator_sprad",
    "kepala_unit",
    "gizi",
    "rehab",
    "cssd",
    "direksi",
];

struct Ctx {
    app: Router,
    pool: PgPool,
    users: Mutex<Vec<Uuid>>,
}

struct Staff {
    id: Uuid,
    cookie: String,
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
    let app = router(AppState::new(pool.clone(), &cfg).unwrap());
    Some(Ctx {
        app,
        pool,
        users: Mutex::new(Vec::new()),
    })
}

impl Ctx {
    /// Buat staf dengan peran hasil seed lalu login.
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
            id,
            cookie: set_cookie.split(';').next().unwrap().to_owned(),
        }
    }

    async fn call(
        &self,
        method: &str,
        path: &str,
        who: &Staff,
        body: Option<Value>,
    ) -> (StatusCode, Value) {
        let mut req = Request::builder()
            .method(method)
            .uri(path)
            .header(header::COOKIE, &who.cookie);
        let body = match body {
            Some(v) => {
                req = req.header(header::CONTENT_TYPE, "application/json");
                Body::from(v.to_string())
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
        let bytes = res.into_body().collect().await.unwrap().to_bytes();
        (
            status,
            serde_json::from_slice(&bytes).unwrap_or(Value::Null),
        )
    }

    async fn permissions(&self, who: &Staff) -> BTreeSet<String> {
        let (status, body) = self.call("GET", "/auth/me", who, None).await;
        assert_eq!(status, StatusCode::OK);
        body["permissions"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap().to_owned())
            .collect()
    }

    async fn cleanup(self) {
        let ids = self.users.lock().unwrap().clone();
        sqlx::query(
            "DELETE FROM user_permission_overrides WHERE user_id = ANY($1) OR granted_by = ANY($1)",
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

fn override_path(target: Uuid, permission: &str) -> String {
    format!("/admin/users/{target}/overrides/{permission}")
}

#[tokio::test]
async fn every_seeded_role_gets_exactly_its_permissions() {
    let Some(ctx) = setup().await else { return };
    for role in ROLES {
        let who = ctx.staff(role).await;
        let expected: BTreeSet<String> = sqlx::query_scalar(
            "SELECT rp.permission FROM role_permissions rp JOIN roles r ON r.id = rp.role_id WHERE r.code = $1",
        )
        .bind(role)
        .fetch_all(&ctx.pool)
        .await
        .unwrap()
        .into_iter()
        .collect();
        assert!(!expected.is_empty(), "{role} tanpa izin");
        assert_eq!(ctx.permissions(&who).await, expected, "izin {role}");

        let (status, _) = ctx
            .call(
                "GET",
                &format!("/admin/users/{}/overrides", who.id),
                &who,
                None,
            )
            .await;
        let want = if role == "super_admin" {
            StatusCode::OK
        } else {
            StatusCode::FORBIDDEN
        };
        assert_eq!(status, want, "akses admin {role}");
    }
    ctx.cleanup().await;
}

#[tokio::test]
async fn allow_adds_deny_removes_and_delete_restores() {
    let Some(ctx) = setup().await else { return };
    let admin = ctx.staff("super_admin").await;
    let nurse = ctx.staff("perawat_bidan").await;
    assert!(!ctx.permissions(&nurse).await.contains("rx.write"));

    let allow = json!({ "effect": "allow", "reason": "Tugas jaga IGD malam" });
    let (s, _) = ctx
        .call(
            "PUT",
            &override_path(nurse.id, "rx.write"),
            &admin,
            Some(allow),
        )
        .await;
    assert_eq!(s, StatusCode::NO_CONTENT);
    assert!(ctx.permissions(&nurse).await.contains("rx.write"));

    // deny menang atas izin bawaan peran.
    let deny = json!({ "effect": "deny", "reason": "Dalam investigasi" });
    let (s, _) = ctx
        .call(
            "PUT",
            &override_path(nurse.id, "vitals.write"),
            &admin,
            Some(deny),
        )
        .await;
    assert_eq!(s, StatusCode::NO_CONTENT);
    assert!(!ctx.permissions(&nurse).await.contains("vitals.write"));

    let (s, body) = ctx
        .call(
            "GET",
            &format!("/admin/users/{}/overrides", nurse.id),
            &admin,
            None,
        )
        .await;
    assert_eq!(s, StatusCode::OK);
    assert_eq!(body["overrides"].as_array().unwrap().len(), 2);

    let (s, _) = ctx
        .call(
            "DELETE",
            &override_path(nurse.id, "vitals.write"),
            &admin,
            None,
        )
        .await;
    assert_eq!(s, StatusCode::NO_CONTENT);
    assert!(ctx.permissions(&nurse).await.contains("vitals.write"));
    ctx.cleanup().await;
}

#[tokio::test]
async fn expired_override_has_no_effect() {
    let Some(ctx) = setup().await else { return };
    let admin = ctx.staff("super_admin").await;
    let cashier = ctx.staff("kasir").await;
    sqlx::query(
        "INSERT INTO user_permission_overrides (user_id, permission, effect, reason, granted_by, expires_at) \
         VALUES ($1, 'rx.write', 'allow', 'kedaluwarsa', $2, now() - interval '1 minute')",
    )
    .bind(cashier.id)
    .bind(admin.id)
    .execute(&ctx.pool)
    .await
    .unwrap();
    assert!(!ctx.permissions(&cashier).await.contains("rx.write"));
    ctx.cleanup().await;
}

#[tokio::test]
async fn override_requests_are_validated() {
    let Some(ctx) = setup().await else { return };
    let admin = ctx.staff("super_admin").await;
    let doctor = ctx.staff("dokter").await;
    let ok_body = json!({ "effect": "allow", "reason": "alasan" });

    let cases = [
        (
            &admin,
            override_path(admin.id, "audit.read"),
            ok_body.clone(),
            StatusCode::FORBIDDEN,
            "SELF_OVERRIDE_FORBIDDEN",
        ),
        (
            &doctor,
            override_path(admin.id, "rx.write"),
            ok_body.clone(),
            StatusCode::FORBIDDEN,
            "FORBIDDEN",
        ),
        (
            &admin,
            override_path(doctor.id, "tidak.dikenal"),
            ok_body.clone(),
            StatusCode::UNPROCESSABLE_ENTITY,
            "UNKNOWN_PERMISSION",
        ),
        (
            &admin,
            override_path(doctor.id, "audit.read"),
            json!({ "effect": "allow", "reason": "   " }),
            StatusCode::UNPROCESSABLE_ENTITY,
            "INVALID_REASON",
        ),
        (
            &admin,
            override_path(doctor.id, "audit.read"),
            json!({ "effect": "allow", "reason": "x", "expires_at": "2000-01-01T00:00:00Z" }),
            StatusCode::UNPROCESSABLE_ENTITY,
            "INVALID_EXPIRY",
        ),
        (
            &admin,
            override_path(Uuid::new_v4(), "audit.read"),
            ok_body.clone(),
            StatusCode::NOT_FOUND,
            "USER_NOT_FOUND",
        ),
    ];
    for (who, path, body, status, code) in cases {
        let (s, b) = ctx.call("PUT", &path, who, Some(body)).await;
        assert_eq!(
            (s, b["error"]["code"].as_str()),
            (status, Some(code)),
            "{path}"
        );
    }
    assert!(!ctx.permissions(&doctor).await.contains("audit.read"));
    ctx.cleanup().await;
}

#[tokio::test]
async fn bootstrap_refuses_weak_password_and_existing_staff() {
    let Some(ctx) = setup().await else { return };
    let weak = create_first_admin(&ctx.pool, "admin", "Admin", "pendek").await;
    assert!(matches!(weak, Err(BootstrapError::InvalidInput(_))));

    let _existing = ctx.staff("kasir").await;
    let again = create_first_admin(&ctx.pool, "admin2", "Admin", "kata-sandi-cukup-panjang").await;
    assert!(matches!(again, Err(BootstrapError::AlreadyInitialized)));
    ctx.cleanup().await;
}
