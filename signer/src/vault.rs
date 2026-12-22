//! Files the signer keeps: the encrypted key and its spending record. Both are owner-readable only.

use std::fs;
use std::io::Write;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

use argon2::Argon2;
use chacha20poly1305::aead::{Aead, KeyInit};
use chacha20poly1305::{ChaCha20Poly1305, Key, Nonce};
use ed25519_dalek::SigningKey;

pub fn write_private(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let temporary = path.with_extension("tmp");
    let fail = |e: std::io::Error| format!("cannot write {}: {e}", path.display());
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .mode(0o600)
        .open(&temporary)
        .map_err(fail)?;
    file.write_all(bytes).map_err(fail)?;
    file.sync_all().map_err(fail)?;
    fs::rename(&temporary, path).map_err(fail)
}

fn cipher(passphrase: &str, salt: &[u8]) -> Result<ChaCha20Poly1305, String> {
    let mut key = [0u8; 32];
    Argon2::default()
        .hash_password_into(passphrase.as_bytes(), salt, &mut key)
        .map_err(|e| format!("key derivation failed: {e}"))?;
    Ok(ChaCha20Poly1305::new(Key::from_slice(&key)))
}

/// Load the wallet key, creating it on first run. Layout: salt(16) nonce(12) ciphertext.
pub fn open_wallet(path: &Path, passphrase: &str) -> Result<SigningKey, String> {
    if passphrase.len() < 16 {
        return Err("SIGNER_PASSPHRASE must be at least 16 characters".into());
    }
    match fs::read(path) {
        Ok(stored) => {
            if stored.len() < 28 {
                return Err("wallet file is damaged".into());
            }
            let secret = cipher(passphrase, &stored[..16])?
                .decrypt(Nonce::from_slice(&stored[16..28]), &stored[28..])
                .map_err(|_| "wrong SIGNER_PASSPHRASE, or the wallet file is damaged")?;
            let secret: [u8; 32] = secret.try_into().map_err(|_| "wallet file is damaged")?;
            Ok(SigningKey::from_bytes(&secret))
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
            let mut random = [0u8; 60];
            getrandom::getrandom(&mut random).map_err(|_| "no randomness available")?;
            let (salt, rest) = random.split_at(16);
            let (nonce, secret) = rest.split_at(12);
            let mut stored = [salt, nonce].concat();
            stored.extend(
                cipher(passphrase, salt)?
                    .encrypt(Nonce::from_slice(nonce), secret)
                    .map_err(|_| "encryption failed")?,
            );
            write_private(path, &stored)?;
            Ok(SigningKey::from_bytes(secret.try_into().expect("32 bytes")))
        }
        Err(e) => Err(format!("cannot read the wallet file: {e}")),
    }
}
