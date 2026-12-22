//! Against swaps Jupiter actually built (unsigned, for a public wallet).

use base64::{engine::general_purpose::STANDARD as B64, Engine};
use miko_signer::guard::{check_instructions, Swap};
use miko_signer::solana::*;

const WALLET: Pubkey = lit("9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM");
const WIF: Pubkey = lit("EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm");

fn load(text: &str) -> (Vec<u8>, Transaction, Vec<Pubkey>) {
    let raw = B64.decode(text.trim()).unwrap();
    let tx = Transaction::parse(&raw).unwrap();
    let loaded: usize = tx
        .lookups
        .iter()
        .map(|l| l.writable.len() + l.readonly.len())
        .sum();
    let mut keys = tx.keys.clone();
    keys.extend((0..loaded).map(|i| [200 + i as u8 % 50; 32]));
    (raw, tx, keys)
}

const BUY: &str = include_str!("fixtures/jupiter_buy.b64");
const SELL: &str = include_str!("fixtures/jupiter_sell.b64");

fn buy(lamports: u64) -> Swap {
    Swap::Buy {
        mint: WIF,
        lamports,
        min_tokens: 1,
    }
}

const SALE: Swap = Swap::Sell {
    mint: WIF,
    tokens: 1_000_000,
    min_lamports: 1,
};

#[test]
fn real_swaps_pass_and_round_trip() {
    for (text, swap) in [(BUY, buy(10_000_000)), (SELL, SALE)] {
        let (raw, tx, keys) = load(text);
        assert_eq!(tx.serialize(), raw);
        check_instructions(&tx, &keys, &WALLET, &swap).unwrap();
    }
}

#[test]
fn associated_accounts_match_the_sdk() {
    assert_eq!(
        encode_key(&associated_token_account(&WALLET, &TOKEN, &WRAPPED_SOL)),
        "8LjUgMjzZuHj8VdyxzkmLLQVmW4C3gd56md1nLd76TNW"
    );
    assert_eq!(
        encode_key(&associated_token_account(&WALLET, &TOKEN, &WIF)),
        "7XX64f8UKE1nxNCSwncCUj3c2FJYdXHmDV5xd5DRdFky"
    );
}

#[test]
fn a_swap_for_another_wallet_or_amount_is_refused() {
    let (_, tx, keys) = load(BUY);
    assert!(check_instructions(&tx, &keys, &[7; 32], &buy(10_000_000)).is_err());
    // Wraps more SOL than was asked for.
    assert!(check_instructions(&tx, &keys, &WALLET, &buy(9_999_999)).is_err());
    // A sale that wraps SOL.
    assert!(check_instructions(&tx, &keys, &WALLET, &SALE).is_err());
}

#[test]
fn any_other_program_or_instruction_is_refused() {
    let (_, tx, keys) = load(BUY);
    let jupiter = keys.iter().position(|k| *k == JUPITER).unwrap();
    let token_program = keys.iter().position(|k| *k == TOKEN).unwrap();

    let mut unknown = keys.clone();
    unknown[jupiter] = [5; 32];
    assert!(check_instructions(&tx, &unknown, &WALLET, &buy(10_000_000)).is_err());

    // A token approval (4), transfer (3) or authority change (6) slipped in.
    for discriminator in [3, 4, 6] {
        let mut hostile = tx.clone();
        let mut extra = hostile.instructions[0].clone();
        extra.program = token_program;
        extra.accounts = vec![0, 0, 0];
        extra.data = vec![discriminator, 1, 0, 0, 0, 0, 0, 0, 0];
        hostile.instructions.push(extra);
        assert!(check_instructions(&hostile, &keys, &WALLET, &buy(10_000_000)).is_err());
    }
}

#[test]
fn garbage_does_not_parse() {
    let (raw, ..) = load(BUY);
    for cut in [0, 1, 70, raw.len() - 1] {
        assert!(Transaction::parse(&raw[..cut]).is_err());
    }
    assert!(Transaction::parse(&[raw, vec![0]].concat()).is_err());
}
