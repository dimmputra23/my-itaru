//! Audit trail dari sisi security-edge. Butuh TEST_DATABASE_URL.

use axum::Router;
use axum::body::Body;
use axum::http::{Request, StatusCode, header};
use http_body_util::BodyExt;
use security_edge::audit::verify;
use security_edge::crypto::hash_password;
use security_edge::{AppState, Config, router};
use serde_json::{Value, json};
use sqlx::PgPool;
use tower::ServiceExt;
use uuid::Uuid;

const PASSWORD: &str = "kata-sandi-uji-panjang";

async fn setup() -> Option<(Router, PgPool)> {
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
    Some((router(AppState::new(pool.clone(), &cfg).unwrap()), pool))
}

async fn create(pool: &PgPool, role: &str) -> (Uuid, String) {
    let username = format!("audit.{}", &Uuid::new_v4().simple().to_string()[..12]);
    let id = sqlx::query_scalar!(
        "INSERT INTO staff_users (username, full_name, password_hash, role_id) \
         SELECT $1, 'Staf Uji', $2, id FROM roles WHERE code = $3 RETURNING id",
        &username,
        hash_password(PASSWORD).unwrap(),
        role
    )
    .fetch_one(pool)
    .await
    .unwrap();
    (id, username)
}

async fn send(
    app: &Router,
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
        Some(v) => {
            req = req.header(header::CONTENT_TYPE, "application/json");
            Body::from(v.to_string())
        }
        None => Body::empty(),
    };
    let res = app.clone().oneshot(req.body(body).unwrap()).await.unwrap();
    let status = res.status();
    let cookie = res
        .headers()
        .get(header::SET_COOKIE)
        .map(|v| v.to_str().unwrap().split(';').next().unwrap().to_owned());
    let bytes = res.into_body().collect().await.unwrap().to_bytes();
    (
        status,
        cookie,
        serde_json::from_slice(&bytes).unwrap_or(Value::Null),
    )
}

async fn login(app: &Router, username: &str, password: &str) -> (StatusCode, Option<String>) {
    let (s, c, _) = send(
        app,
        "POST",
        "/auth/login",
        None,
        Some(json!({ "username": username, "password": password })),
    )
    .await;
    (s, c)
}

async fn actions_for(pool: &PgPool, user: Uuid) -> Vec<(String, String)> {
    sqlx::query!(
        "SELECT action, outcome FROM audit_events WHERE actor_user_id = $1 ORDER BY id",
        user
    )
    .fetch_all(pool)
    .await
    .unwrap()
    .into_iter()
    .map(|row| (row.action, row.outcome))
    .collect()
}

#[tokio::test]
async fn auth_events_are_recorded_without_secrets() {
    let Some((app, pool)) = setup().await else {
        return;
    };
    let (id, username) = create(&pool, "kasir").await;

    assert_eq!(
        login(&app, &username, "salah").await.0,
        StatusCode::UNAUTHORIZED
    );
    let (status, cookie) = login(&app, &username, PASSWORD).await;
    assert_eq!(status, StatusCode::OK);
    let (status, _, _) = send(&app, "POST", "/auth/logout", cookie.as_deref(), None).await;
    assert_eq!(status, StatusCode::NO_CONTENT);

    let got = actions_for(&pool, id).await;
    let want = [
        ("auth.login.failure", "denied"),
        ("auth.login.success", "success"),
        ("auth.logout", "success"),
    ];
    assert_eq!(got, want.map(|(a, o)| (a.to_owned(), o.to_owned())));

    // Tidak ada password, token, atau username di audit.
    let dump = sqlx::query_scalar!(
        "SELECT coalesce(string_agg(details::text, ' '), '') AS \"dump!\" \
         FROM audit_events WHERE actor_user_id = $1",
        id
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    for secret in [PASSWORD, "salah", username.as_str()] {
        assert!(!dump.contains(secret), "audit memuat {secret}");
    }
    let session_linked = sqlx::query_scalar!(
        "SELECT session_id IS NOT NULL AS \"session_linked!\" \
         FROM audit_events WHERE actor_user_id = $1 AND action = 'auth.login.success'",
        id
    )
    .fetch_one(&pool)
    .await
    .unwrap();
    assert!(session_linked);
    sqlx::query!("DELETE FROM staff_users WHERE id = $1", id)
        .execute(&pool)
        .await
        .unwrap();
}

#[tokio::test]
async fn override_changes_are_audited_and_verify_needs_audit_read() {
    let Some((app, pool)) = setup().await else {
        return;
    };
    let (admin, admin_name) = create(&pool, "super_admin").await;
    let (nurse, nurse_name) = create(&pool, "perawat_bidan").await;
    let admin_cookie = login(&app, &admin_name, PASSWORD).await.1.unwrap();
    let nurse_cookie = login(&app, &nurse_name, PASSWORD).await.1.unwrap();

    let path = format!("/admin/users/{nurse}/overrides/rx.write");
    let body = json!({ "effect": "allow", "reason": "jaga IGD" });
    assert_eq!(
        send(&app, "PUT", &path, Some(&admin_cookie), Some(body))
            .await
            .0,
        StatusCode::NO_CONTENT
    );
    assert_eq!(
        send(&app, "DELETE", &path, Some(&admin_cookie), None)
            .await
            .0,
        StatusCode::NO_CONTENT
    );

    let rows = sqlx::query!(
        "SELECT action, resource_id, details FROM audit_events \
         WHERE actor_user_id = $1 AND action LIKE 'rbac.%' ORDER BY id",
        admin
    )
    .fetch_all(&pool)
    .await
    .unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0].action, "rbac.override.set");
    assert_eq!(
        rows[0].resource_id.as_deref(),
        Some(nurse.to_string().as_str())
    );
    assert_eq!(rows[0].details["permission"], "rx.write");
    assert!(
        !rows[0].details.to_string().contains("jaga IGD"),
        "alasan bebas tidak boleh masuk audit"
    );
    assert_eq!(rows[1].action, "rbac.override.delete");

    let (status, _, _) = send(
        &app,
        "GET",
        "/admin/audit/verify",
        Some(&nurse_cookie),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::FORBIDDEN);
    let (status, _, report) = send(
        &app,
        "GET",
        "/admin/audit/verify",
        Some(&admin_cookie),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(report["intact"], true);
    assert_eq!(report["last_hash"].as_str().map(str::len), Some(64));

    sqlx::query!(
        "DELETE FROM user_permission_overrides WHERE granted_by = $1",
        admin
    )
    .execute(&pool)
    .await
    .unwrap();
    sqlx::query!(
        "DELETE FROM staff_users WHERE id = ANY($1)",
        &vec![admin, nurse]
    )
    .execute(&pool)
    .await
    .unwrap();
}

#[tokio::test]
async fn verifier_reports_tampering_inside_rolled_back_transaction() {
    let Some((_app, pool)) = setup().await else {
        return;
    };
    let mut tx = pool.begin().await.unwrap();
    let id = sqlx::query_scalar!(
        "INSERT INTO audit_events (actor_kind, action, outcome) VALUES ('system', 'uji.tamper.event', 'success') RETURNING id",
    )
    .fetch_one(&mut *tx)
    .await
    .unwrap();
    assert!(verify(&mut *tx).await.unwrap().intact);

    sqlx::query!("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_mutation")
        .execute(&mut *tx)
        .await
        .unwrap();
    sqlx::query!(
        "UPDATE audit_events SET outcome = 'denied' WHERE id = $1",
        id
    )
    .execute(&mut *tx)
    .await
    .unwrap();
    let report = verify(&mut *tx).await.unwrap();
    assert!(!report.intact);
    assert_eq!(report.first_broken_id, Some(id));
    tx.rollback().await.unwrap();
}
