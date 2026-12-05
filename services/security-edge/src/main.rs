use std::io::BufRead;

use security_edge::auth::db_error_kind;
use security_edge::bootstrap::create_first_admin;
use security_edge::{AppState, Config, lazy_pool, router};

const USAGE: &str = "pemakaian: security-edge [create-admin <username> <nama lengkap>]\n\
create-admin membaca password dari baris pertama stdin dan hanya berjalan bila belum ada staf.";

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
            let pool = sqlx::PgPool::connect(config.database_url())
                .await
                .map_err(|e| format!("database: {}", db_error_kind(&e)))?;
            let id = create_first_admin(&pool, username, full_name, password).await?;
            println!("Super Admin dibuat: {id}");
            Ok(())
        }
        _ => Err(USAGE.into()),
    }
}

async fn serve(config: Config) -> Result<(), Box<dyn std::error::Error>> {
    let state = AppState::new(lazy_pool(&config)?, &config);
    let listener = tokio::net::TcpListener::bind(&config.bind_addr).await?;
    tracing::info!(addr = %config.bind_addr, "security-edge listening");
    axum::serve(listener, router(state))
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
