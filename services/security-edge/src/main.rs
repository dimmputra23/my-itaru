use std::io::{BufRead, Write};

use security_edge::audit::verify;
use security_edge::auth::db_error_kind;
use security_edge::bootstrap::create_first_admin;
use security_edge::{AppState, Config, lazy_pool, router};

const USAGE: &str = "pemakaian: security-edge [create-admin <username> <nama lengkap> | verify-audit [file-jangkar]]\n\
create-admin membaca password dari baris pertama stdin dan hanya berjalan bila belum ada staf.\n\
verify-audit memeriksa rantai audit; bila utuh dan file-jangkar diberikan, hash terakhir ditambahkan ke file itu.";

#[tokio::main]
async fn main() -> std::process::ExitCode {
    tracing_subscriber::fmt().with_target(false).init();
    match run().await {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(e) => {
            // Display, bukan Debug: pesan error tidak memuat nilai rahasia.
            eprintln!("error: {e}");
            std::process::ExitCode::FAILURE
        }
    }
}

async fn run() -> Result<(), Box<dyn std::error::Error>> {
    let config = Config::from_env()?;
    let args: Vec<String> = std::env::args().skip(1).collect();

    match args.as_slice() {
        [] => serve(config).await,
        [cmd, username, full_name] if cmd == "create-admin" => {
            let mut password = String::new();
            std::io::stdin().lock().read_line(&mut password)?;
            let password = password.trim_end_matches(['\r', '\n']);
            let pool = connect(&config).await?;
            let id = create_first_admin(&pool, username, full_name, password).await?;
            println!("Super Admin dibuat: {id}");
            Ok(())
        }
        [cmd, rest @ ..] if cmd == "verify-audit" && rest.len() <= 1 => {
            let pool = connect(&config).await?;
            let report = verify(&pool)
                .await
                .map_err(|e| format!("database: {}", db_error_kind(&e)))?;
            println!("{}", serde_json::to_string_pretty(&report)?);
            if !report.intact {
                return Err(
                    format!("rantai audit rusak mulai id {:?}", report.first_broken_id).into(),
                );
            }
            if let (Some(path), Some(id), Some(hash)) =
                (rest.first(), report.last_id, &report.last_hash)
            {
                let line = format!("{} {id} {hash}\n", chrono::Utc::now().to_rfc3339());
                std::fs::OpenOptions::new()
                    .create(true)
                    .append(true)
                    .open(path)?
                    .write_all(line.as_bytes())?;
                println!("jangkar ditambahkan ke {path}");
            }
            Ok(())
        }
        _ => Err(USAGE.into()),
    }
}

async fn connect(config: &Config) -> Result<sqlx::PgPool, String> {
    sqlx::PgPool::connect(config.database_url())
        .await
        .map_err(|e| format!("database: {}", db_error_kind(&e)))
}

async fn serve(config: Config) -> Result<(), Box<dyn std::error::Error>> {
    let state = AppState::new(lazy_pool(&config)?, &config)?;
    let listener = tokio::net::TcpListener::bind(&config.bind_addr).await?;
    tracing::info!(addr = %config.bind_addr, "security-edge listening");
    axum::serve(listener, router(state))
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
