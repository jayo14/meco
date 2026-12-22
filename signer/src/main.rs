//! Serves one JSON request per line on a private Unix socket. Requests are handled one at a time,
//! so two buys can never both slip under the same limit.

use std::io::{BufRead, BufReader, Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::time::Duration;

use miko_signer::chain::{Chain, Rpc};
use miko_signer::service::{Request, Service};
use miko_signer::solana::encode_key;
use miko_signer::vault::open_wallet;
use serde_json::json;

const MAX_REQUEST: u64 = 16 * 1024;

fn serve<C: Chain>(service: &mut Service<C>, mut stream: UnixStream) -> std::io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(5)))?;
    stream.set_write_timeout(Some(Duration::from_secs(5)))?;
    let mut line = String::new();
    BufReader::new(Read::take(&stream, MAX_REQUEST)).read_line(&mut line)?;
    let reply = serde_json::from_str::<Request>(&line)
        .map_err(|_| "unreadable request".to_string())
        .and_then(|request| service.handle(request));
    let body = match reply {
        Ok(result) => json!({"ok": true, "result": result}),
        Err(error) => json!({"ok": false, "error": error}),
    };
    writeln!(stream, "{body}")
}

fn env(name: &str) -> Result<String, String> {
    std::env::var(name)
        .ok()
        .filter(|v| !v.is_empty())
        .ok_or_else(|| format!("{name} is not set"))
}

fn run() -> Result<(), String> {
    let dir = PathBuf::from(env("SIGNER_DIR").unwrap_or_else(|_| "signer-data".into()));
    let socket = PathBuf::from(env("SIGNER_SOCKET")?);
    std::fs::create_dir_all(&dir).map_err(|e| format!("cannot create {}: {e}", dir.display()))?;
    let key = open_wallet(&dir.join("wallet.key"), &env("SIGNER_PASSPHRASE")?)?;
    let mut service = Service::open(
        key,
        Rpc::new(env("SOLANA_RPC_URL")?),
        dir.join("record.json"),
    )?;

    let _ = std::fs::remove_file(&socket);
    let listener = UnixListener::bind(&socket).map_err(|e| format!("cannot listen: {e}"))?;
    std::fs::set_permissions(&socket, std::fs::Permissions::from_mode(0o660))
        .map_err(|e| format!("cannot protect the socket: {e}"))?;
    println!("trading wallet {}", encode_key(&service.address()));
    for stream in listener.incoming() {
        let outcome = stream.and_then(|s| serve(&mut service, s));
        if let Err(error) = outcome {
            eprintln!("connection failed: {error}");
        }
    }
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("miko-signer: {error}");
        std::process::exit(1);
    }
}
