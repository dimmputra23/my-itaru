//! Membuat Super Admin pertama. Hanya berjalan bila belum ada staf sama sekali, jadi tidak bisa
//! dipakai untuk menambah admin diam-diam setelah sistem berjalan.

use std::fmt;

use sqlx::PgPool;
use uuid::Uuid;

use crate::crypto::hash_password;

pub const MIN_PASSWORD_CHARS: usize = 12;

#[derive(Debug)]
pub enum BootstrapError {
    InvalidInput(&'static str),
    AlreadyInitialized,
    MissingRole,
    Database(sqlx::Error),
    Hash,
}

impl fmt::Display for BootstrapError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidInput(m) => write!(f, "{m}"),
            Self::AlreadyInitialized => {
                write!(f, "sudah ada akun staf; buat admin baru lewat aplikasi")
            }
            Self::MissingRole => write!(
                f,
                "peran super_admin belum ada; jalankan alembic upgrade head"
            ),
            Self::Database(e) => write!(f, "database: {}", crate::auth::db_error_kind(e)),
            Self::Hash => write!(f, "gagal membuat hash password"),
        }
    }
}

impl std::error::Error for BootstrapError {}

impl From<sqlx::Error> for BootstrapError {
    fn from(e: sqlx::Error) -> Self {
        Self::Database(e)
    }
}

pub async fn create_first_admin(
    pool: &PgPool,
    username: &str,
    full_name: &str,
    password: &str,
) -> Result<Uuid, BootstrapError> {
    let username = username.trim();
    let full_name = full_name.trim();
    if username.is_empty() || full_name.is_empty() {
        return Err(BootstrapError::InvalidInput(
            "username dan nama lengkap wajib diisi",
        ));
    }
    if password.chars().count() < MIN_PASSWORD_CHARS {
        return Err(BootstrapError::InvalidInput("password minimal 12 karakter"));
    }
    let hash = hash_password(password).map_err(|_| BootstrapError::Hash)?;

    let mut tx = pool.begin().await?;
    // Kunci tabel agar dua bootstrap bersamaan tidak sama-sama lolos cek "belum ada staf".
    sqlx::query("LOCK TABLE staff_users IN EXCLUSIVE MODE")
        .execute(&mut *tx)
        .await?;
    let existing: i64 = sqlx::query_scalar("SELECT count(*) FROM staff_users")
        .fetch_one(&mut *tx)
        .await?;
    if existing > 0 {
        return Err(BootstrapError::AlreadyInitialized);
    }
    let role_id: Option<Uuid> =
        sqlx::query_scalar("SELECT id FROM roles WHERE code = 'super_admin'")
            .fetch_optional(&mut *tx)
            .await?;
    let role_id = role_id.ok_or(BootstrapError::MissingRole)?;
    let id: Uuid = sqlx::query_scalar(
        "INSERT INTO staff_users (username, full_name, password_hash, role_id) \
         VALUES ($1, $2, $3, $4) RETURNING id",
    )
    .bind(username)
    .bind(full_name)
    .bind(hash)
    .bind(role_id)
    .fetch_one(&mut *tx)
    .await?;
    tx.commit().await?;
    Ok(id)
}
