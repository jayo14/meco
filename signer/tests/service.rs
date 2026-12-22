mod common;

use base64::{engine::general_purpose::STANDARD as B64, Engine};
use common::{sol, token, FakeChain};
use ed25519_dalek::{Signature, Signer, SigningKey};
use miko_signer::policy::Limits;
use miko_signer::service::{limits_message, Request, Service};
use miko_signer::solana::*;
use miko_signer::vault::open_wallet;

const SOL: u64 = 1_000_000_000;
const PASSPHRASE: &str = "a long enough passphrase";

fn temporary(name: &str) -> std::path::PathBuf {
    let dir = std::env::temp_dir().join(format!("miko-signer-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

fn owner() -> SigningKey {
    SigningKey::from_bytes(&[8; 32])
}

fn owner_address() -> String {
    encode_key(&owner().verifying_key().to_bytes())
}

fn service(name: &str) -> (Service<FakeChain>, FakeChain) {
    let dir = temporary(name);
    let chain = FakeChain::default();
    let key = open_wallet(&dir.join("wallet.key"), PASSPHRASE).unwrap();
    let service = Service::open(key, chain.clone(), dir.join("record.json")).unwrap();
    chain.0.borrow_mut().now.insert(service.address(), sol(SOL));
    (service, chain)
}

#[test]
fn the_wallet_survives_a_restart_and_needs_its_passphrase() {
    let path = temporary("vault").join("wallet.key");
    let first = open_wallet(&path, PASSPHRASE).unwrap();
    assert_eq!(
        open_wallet(&path, PASSPHRASE).unwrap().to_bytes(),
        first.to_bytes()
    );
    assert!(open_wallet(&path, "a different passphrase").is_err());
    assert!(open_wallet(&path, "short").is_err());
    assert!(!std::fs::read(&path)
        .unwrap()
        .windows(32)
        .any(|w| w == first.to_bytes()));
}

#[test]
fn money_only_goes_back_to_the_owner_and_the_owner_is_fixed() {
    let (mut signer, chain) = service("withdraw");
    assert!(signer.handle(Request::Withdraw { lamports: 1 }).is_err());
    signer
        .handle(Request::SetOwner {
            owner: owner_address(),
        })
        .unwrap();
    let thief = encode_key(&[6; 32]);
    assert!(signer.handle(Request::SetOwner { owner: thief }).is_err());
    assert!(signer.handle(Request::Withdraw { lamports: SOL }).is_err());
    signer
        .handle(Request::Withdraw { lamports: SOL / 2 })
        .unwrap();

    let sent = chain.0.borrow().sent[0].clone();
    let tx = Transaction::parse(&sent).unwrap();
    assert_eq!(
        tx.keys,
        vec![signer.address(), owner().verifying_key().to_bytes(), SYSTEM]
    );
    assert_eq!(tx.instructions[0].data[4..], (SOL / 2).to_le_bytes());
    let wallet = ed25519_dalek::VerifyingKey::from_bytes(&signer.address()).unwrap();
    wallet
        .verify_strict(&tx.message, &Signature::from_bytes(&tx.signatures[0]))
        .unwrap();
}

#[test]
fn raising_a_limit_needs_a_fresh_owner_signature() {
    let (mut signer, _) = service("limits");
    signer
        .handle(Request::SetOwner {
            owner: owner_address(),
        })
        .unwrap();
    let higher = Limits {
        max_per_trade: SOL,
        ..Limits::default()
    };
    let set = |signer: &mut Service<FakeChain>, limits, signature| {
        signer.handle(Request::SetLimits { limits, signature })
    };
    assert!(set(&mut signer, higher, None).is_err());
    let signature = B64.encode(
        owner()
            .sign(limits_message(&higher, 0).as_bytes())
            .to_bytes(),
    );
    set(&mut signer, higher, Some(signature.clone())).unwrap();
    // Lowering is free; replaying the old signature to raise again is not.
    set(&mut signer, Limits::default(), None).unwrap();
    assert!(set(&mut signer, higher, Some(signature)).is_err());
}

#[test]
fn a_buy_over_a_limit_is_refused_before_anything_is_signed() {
    let (mut signer, _) = service("buy");
    let buy = |signer: &mut Service<FakeChain>, lamports| {
        signer.handle(Request::Buy {
            transaction: "AA==".into(),
            mint: encode_key(&[2; 32]),
            lamports,
            min_tokens: 1,
        })
    };
    assert!(buy(&mut signer, 1).unwrap_err().contains("owner"));
    signer
        .handle(Request::SetOwner {
            owner: owner_address(),
        })
        .unwrap();
    assert_eq!(buy(&mut signer, SOL).unwrap_err(), "OverTradeLimit");
    signer.handle(Request::Stop).unwrap();
    assert_eq!(buy(&mut signer, 1).unwrap_err(), "Stopped");
}

/// An unsigned one-instruction Jupiter transaction for `wallet`.
fn swap_transaction(wallet: Pubkey, token_account: Pubkey) -> String {
    let mut tx = vec![1];
    tx.extend([0; 64]);
    tx.extend([0x80, 1, 0, 1, 3]);
    for key in [wallet, token_account, JUPITER] {
        tx.extend(key);
    }
    tx.extend([0; 32]); // blockhash
    tx.extend([1, 2, 2, 0, 1, 1, 0]); // one instruction for Jupiter
    tx.push(0); // no lookup tables
    B64.encode(tx)
}

#[test]
fn buys_and_losing_sells_count_against_the_day() {
    let (mut signer, chain) = service("day");
    signer
        .handle(Request::SetOwner {
            owner: owner_address(),
        })
        .unwrap();
    let wallet = signer.address();
    let coin = [2; 32];
    let account = associated_token_account(&wallet, &TOKEN, &coin);
    let after = |lamports, tokens| {
        let mut world = chain.0.borrow_mut();
        world.then.insert(wallet, Some(sol(lamports)));
        world
            .then
            .insert(account, Some(token(coin, wallet, tokens)));
    };
    let settle = || {
        let mut world = chain.0.borrow_mut();
        let then = std::mem::take(&mut world.then);
        for (key, value) in then {
            world.now.insert(key, value.unwrap());
        }
    };

    after(SOL - 50_000_000, 1_000);
    let signed = signer
        .handle(Request::Buy {
            transaction: swap_transaction(wallet, account),
            mint: encode_key(&coin),
            lamports: 50_000_000,
            min_tokens: 900,
        })
        .unwrap();
    let raw = B64.decode(signed["transaction"].as_str().unwrap()).unwrap();
    let tx = Transaction::parse(&raw).unwrap();
    ed25519_dalek::VerifyingKey::from_bytes(&wallet)
        .unwrap()
        .verify_strict(&tx.message, &Signature::from_bytes(&tx.signatures[0]))
        .unwrap();
    settle();
    let status = signer.handle(Request::Status).unwrap();
    assert_eq!(status["spent_today"], 50_000_000);
    assert_eq!(status["open_positions"], 1);

    after(SOL - 50_000_000 + 20_000_000, 0);
    signer
        .handle(Request::Sell {
            transaction: swap_transaction(wallet, account),
            mint: encode_key(&coin),
            tokens: 1_000,
            min_lamports: 1,
        })
        .unwrap();
    settle();
    let status = signer.handle(Request::Status).unwrap();
    assert_eq!(status["lost_today"], 30_000_000);
}
