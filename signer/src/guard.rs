//! What a swap may do. First the instructions are read, then the simulated outcome is compared
//! with the wallet's state now. Both must agree with what was asked for.

use crate::chain::Account;
use crate::solana::*;

/// Fees, tips and account rent a swap may cost on top of the amount being swapped.
pub const MAX_OVERHEAD: u64 = 10_000_000; // 0.01 SOL

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Swap {
    Buy {
        mint: Pubkey,
        lamports: u64,
        min_tokens: u64,
    },
    Sell {
        mint: Pubkey,
        tokens: u64,
        min_lamports: u64,
    },
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Outcome {
    /// Change in the wallet's SOL balance, fees included.
    pub lamports: i128,
    /// Change in the wallet's balance of the swapped token.
    pub tokens: i128,
}

/// `keys` is every account of the transaction, those from lookup tables included.
pub fn check_instructions(
    tx: &Transaction,
    keys: &[Pubkey],
    wallet: &Pubkey,
    swap: &Swap,
) -> Result<(), String> {
    if tx.required_signatures != 1 || keys.first() != Some(wallet) {
        return Err("this wallet must be the only signer and fee payer".into());
    }
    let wrapped = associated_token_account(wallet, &TOKEN, &WRAPPED_SOL);
    let mut swaps = 0;
    for ix in &tx.instructions {
        let program = keys.get(ix.program).ok_or("unknown program index")?;
        let account = |n: usize| -> Result<Pubkey, String> {
            ix.accounts
                .get(n)
                .and_then(|i| keys.get(*i))
                .copied()
                .ok_or_else(|| "unknown account index".to_string())
        };
        match *program {
            COMPUTE_BUDGET => {}
            JUPITER => swaps += 1,
            SYSTEM => {
                // Only: wrap the SOL being spent into this wallet's own wrapped-SOL account.
                let &Swap::Buy { lamports, .. } = swap else {
                    return Err("a sell must not move SOL out".into());
                };
                let amount = ix
                    .data
                    .get(4..12)
                    .map(|b| u64::from_le_bytes(b.try_into().expect("8 bytes")));
                if ix.data.len() != 12
                    || ix.data[..4] != 2u32.to_le_bytes()
                    || account(0)? != *wallet
                    || account(1)? != wrapped
                    || amount.is_none_or(|a| a > lamports)
                {
                    return Err("SOL may only be wrapped for this swap".into());
                }
            }
            TOKEN | TOKEN_2022 => match ix.data.first() {
                Some(17) => {} // SyncNative
                Some(9)
                    if account(0)? == wrapped
                        && account(1)? == *wallet
                        && account(2)? == *wallet => {} // unwrap back to the wallet
                _ => return Err("token instruction not allowed".into()),
            },
            ATA => {
                if !matches!(ix.data.as_slice(), [] | [0] | [1])
                    || account(0)? != *wallet
                    || account(2)? != *wallet
                {
                    return Err("may only create this wallet's token accounts".into());
                }
            }
            other => return Err(format!("program {} is not allowed", encode_key(&other))),
        }
    }
    if swaps != 1 {
        return Err("expected exactly one Jupiter swap".into());
    }
    Ok(())
}

/// A token account of `wallet`, as far as safety is concerned.
struct Holding<'a> {
    mint: &'a [u8],
    amount: u64,
    /// Delegate, state, delegated amount and close authority.
    control: &'a [u8],
}

fn holding<'a>(account: Option<&'a Account>, wallet: &Pubkey) -> Option<Holding<'a>> {
    let account = account?;
    let data = &account.data;
    // Token-2022 accounts with extensions carry an account type byte (2) after the base layout.
    let is_token_account = (account.owner == TOKEN || account.owner == TOKEN_2022)
        && data.len() >= 165
        && (data.len() == 165 || data[165] == 2);
    if !is_token_account || data[32..64] != wallet[..] {
        return None;
    }
    Some(Holding {
        mint: &data[..32],
        amount: u64::from_le_bytes(data[64..72].try_into().expect("8 bytes")),
        control: &data[72..165],
    })
}

fn has_delegate_or_closer(control: &[u8]) -> bool {
    control[..4] != [0; 4] || control[57..61] != [0; 4]
}

/// Nothing may leave the wallet except what `swap` names, and the swap must deliver.
pub fn check_outcome(
    keys: &[Pubkey],
    before: &[Option<Account>],
    after: &[Option<Account>],
    wallet: &Pubkey,
    swap: &Swap,
) -> Result<Outcome, String> {
    let traded = match swap {
        Swap::Buy { mint, .. } | Swap::Sell { mint, .. } => mint,
    };
    let lamports = |list: &[Option<Account>]| list[0].as_ref().map_or(0, |a| a.lamports);
    let mut outcome = Outcome {
        lamports: i128::from(lamports(after)) - i128::from(lamports(before)),
        tokens: 0,
    };
    match &after[0] {
        Some(a) if a.owner == SYSTEM && a.data.is_empty() => {}
        _ => return Err("the wallet account itself would change".into()),
    }

    for i in 1..keys.len() {
        let old = holding(before[i].as_ref(), wallet);
        let new = holding(after[i].as_ref(), wallet);
        if let Some(old) = &old {
            let wrapped_sol = old.mint == WRAPPED_SOL;
            match &new {
                // Unwrapping closes the account; the instruction check sends it to the wallet.
                None if wrapped_sol => {}
                None => return Err("a token account would be closed or taken".into()),
                Some(new) if new.control != old.control => {
                    return Err("a token account's permissions would change".into())
                }
                Some(new) if new.amount < old.amount && !wrapped_sol => {
                    let lost = old.amount - new.amount;
                    match swap {
                        Swap::Sell { mint, tokens, .. } if old.mint == mint && lost <= *tokens => {}
                        _ => return Err("tokens would leave the wallet".into()),
                    }
                }
                Some(_) => {}
            }
        } else if let Some(new) = &new {
            if has_delegate_or_closer(new.control) {
                return Err("a new token account would be controlled by someone else".into());
            }
        }
        for (side, sign) in [(&old, -1i128), (&new, 1)] {
            if let Some(h) = side {
                if h.mint == traded {
                    outcome.tokens += sign * i128::from(h.amount);
                }
            }
        }
    }

    match *swap {
        Swap::Buy {
            lamports,
            min_tokens,
            ..
        } => {
            if -outcome.lamports > i128::from(lamports) + i128::from(MAX_OVERHEAD) {
                return Err("it would spend more SOL than asked".into());
            }
            if outcome.tokens < i128::from(min_tokens.max(1)) {
                return Err("the tokens would not arrive in this wallet".into());
            }
        }
        Swap::Sell {
            tokens,
            min_lamports,
            ..
        } => {
            if outcome.tokens >= 0 || -outcome.tokens > i128::from(tokens) {
                return Err("it would not sell the amount asked".into());
            }
            if outcome.lamports <= 0
                || outcome.lamports + i128::from(MAX_OVERHEAD) < i128::from(min_lamports)
            {
                return Err("the SOL would not arrive in this wallet".into());
            }
        }
    }
    Ok(outcome)
}
