mod common;

use common::{sol, token};
use miko_signer::chain::Account;
use miko_signer::guard::{check_outcome, Swap, MAX_OVERHEAD};

const WALLET: [u8; 32] = [1; 32];
const COIN: [u8; 32] = [2; 32];
const OTHER_COIN: [u8; 32] = [3; 32];
const THIEF: [u8; 32] = [4; 32];
const START: u64 = 1_000_000_000;

type Accounts = Vec<Option<Account>>;

/// Wallet, the traded coin's account, and another coin the wallet holds.
fn wallet(lamports: u64, coin: u64) -> Accounts {
    vec![
        Some(sol(lamports)),
        Some(token(COIN, WALLET, coin)),
        Some(token(OTHER_COIN, WALLET, 500)),
    ]
}

fn check(before: &Accounts, after: &Accounts, swap: Swap) -> Result<(), String> {
    check_outcome(&[[0; 32]; 3], before, after, &WALLET, &swap).map(|_| ())
}

const BUY: Swap = Swap::Buy {
    mint: COIN,
    lamports: 50_000_000,
    min_tokens: 1_000,
};
const SELL: Swap = Swap::Sell {
    mint: COIN,
    tokens: 1_000,
    min_lamports: 40_000_000,
};

#[test]
fn an_honest_buy_and_sell_pass() {
    let bought = wallet(START - 52_000_000, 1_000);
    check(&wallet(START, 0), &bought, BUY).unwrap();
    check(&bought, &wallet(START - 8_000_000, 0), SELL).unwrap();
}

#[test]
fn a_buy_must_deliver_and_cost_no_more_than_asked() {
    let before = wallet(START, 0);
    let too_dear = wallet(START - 50_000_000 - MAX_OVERHEAD - 1, 1_000);
    assert!(check(&before, &too_dear, BUY).is_err());
    // Tokens sent to someone else: none arrive.
    assert!(check(&before, &wallet(START - 50_000_000, 0), BUY).is_err());
}

#[test]
fn a_sell_must_pay_this_wallet_and_sell_no_more_than_asked() {
    let before = wallet(START, 2_000);
    assert!(check(&before, &wallet(START + 45_000_000, 0), SELL).is_err());
    assert!(check(&before, &wallet(START - 5_000, 1_000), SELL).is_err());
    check(&before, &wallet(START + 45_000_000, 1_000), SELL).unwrap();
}

#[test]
fn nothing_else_may_leave_or_change() {
    let before = wallet(START, 0);
    let honest = wallet(START - 50_000_000, 1_000);
    let tamper = |change: &dyn Fn(&mut Accounts)| {
        let mut after = honest.clone();
        change(&mut after);
        check(&before, &after, BUY)
    };
    // Drain another coin, close it, hand it over, or leave a delegate on it.
    assert!(tamper(&|a| a[2] = Some(token(OTHER_COIN, WALLET, 0))).is_err());
    assert!(tamper(&|a| a[2] = None).is_err());
    assert!(tamper(&|a| a[2] = Some(token(OTHER_COIN, THIEF, 500))).is_err());
    assert!(tamper(&|a| a[2].as_mut().unwrap().data[72] = 1).is_err());
    // A delegate on a newly created account.
    let mut fresh = before.clone();
    fresh[1] = None;
    let mut delegated = honest.clone();
    delegated[1].as_mut().unwrap().data[72] = 1;
    assert!(check(&fresh, &delegated, BUY).is_err());
    // The wallet account reassigned to a program.
    assert!(tamper(&|a| a[0].as_mut().unwrap().owner = THIEF).is_err());
}
