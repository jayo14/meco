//! The commands the signer accepts. Every limit is checked here, against the signer's own records.

use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;
use std::time::{SystemTime, UNIX_EPOCH};

use base64::{engine::general_purpose::STANDARD as B64, Engine};
use ed25519_dalek::{Signature, Signer, SigningKey, VerifyingKey};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::chain::Chain;
use crate::guard::{check_instructions, check_outcome, Swap};
use crate::policy::{check_buy, Limits, WalletState};
use crate::solana::*;
use crate::vault::write_private;

/// A buy not visible on chain after this long is taken to have failed.
const SETTLE_SECONDS: u64 = 120;
const BASE_FEE: u64 = 5_000;

#[derive(Debug, Deserialize)]
#[serde(tag = "cmd", rename_all = "snake_case")]
pub enum Request {
    Status,
    SetOwner {
        owner: String,
    },
    /// The exact text the owner signs to approve `limits`.
    LimitsMessage {
        limits: Limits,
    },
    SetLimits {
        limits: Limits,
        signature: Option<String>,
    },
    Buy {
        transaction: String,
        mint: String,
        lamports: u64,
        min_tokens: u64,
    },
    Sell {
        transaction: String,
        mint: String,
        tokens: u64,
        min_lamports: u64,
    },
    Withdraw {
        lamports: u64,
    },
    Stop,
    Resume,
}

#[derive(Debug, Clone, Copy, Default, Serialize, Deserialize)]
struct Cost {
    lamports: u64,
    tokens: u64,
    bought_at: u64,
}

#[derive(Debug, Default, Serialize, Deserialize)]
struct Record {
    owner: Option<String>,
    #[serde(default)]
    limits: Limits,
    day: u64,
    spent: u64,
    lost: u64,
    stopped: bool,
    /// Grows with every limit change, so a signature cannot be used twice.
    nonce: u64,
    costs: BTreeMap<String, Cost>,
}

pub fn limits_message(limits: &Limits, nonce: u64) -> String {
    format!(
        "Miko trading wallet limits (lamports)\nper trade: {}\nper day: {}\ndaily loss: {}\n\
         open trades: {}\nfee reserve: {}\nchange number: {}",
        limits.max_per_trade,
        limits.max_daily_spend,
        limits.max_daily_loss,
        limits.max_open_positions,
        limits.fee_reserve,
        nonce
    )
}

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs())
}

pub struct Service<C> {
    key: SigningKey,
    chain: C,
    path: PathBuf,
    record: Record,
}

impl<C: Chain> Service<C> {
    pub fn open(key: SigningKey, chain: C, path: PathBuf) -> Result<Self, String> {
        let record = match fs::read(&path) {
            // A damaged record must stop the signer, not reset the day's spending.
            Ok(bytes) => serde_json::from_slice(&bytes)
                .map_err(|_| "the signer's record file is damaged".to_string())?,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Record::default(),
            Err(e) => return Err(format!("cannot read the record file: {e}")),
        };
        Ok(Self {
            key,
            chain,
            path,
            record,
        })
    }

    pub fn address(&self) -> Pubkey {
        self.key.verifying_key().to_bytes()
    }

    pub fn handle(&mut self, request: Request) -> Result<Value, String> {
        let today = now() / 86_400;
        if self.record.day != today {
            self.record.day = today;
            self.record.spent = 0;
            self.record.lost = 0;
        }
        match request {
            Request::Status => self.status(),
            Request::SetOwner { owner } => self.set_owner(owner),
            Request::LimitsMessage { limits } => {
                Ok(json!({"message": limits_message(&limits, self.record.nonce)}))
            }
            Request::SetLimits { limits, signature } => self.set_limits(limits, signature),
            Request::Buy {
                transaction,
                mint,
                lamports,
                min_tokens,
            } => self.buy(&transaction, &mint, lamports, min_tokens),
            Request::Sell {
                transaction,
                mint,
                tokens,
                min_lamports,
            } => self.sell(&transaction, &mint, tokens, min_lamports),
            Request::Withdraw { lamports } => self.withdraw(lamports),
            Request::Stop => self.set_stopped(true),
            Request::Resume => self.set_stopped(false),
        }
    }

    fn save(&self) -> Result<(), String> {
        let bytes = serde_json::to_vec_pretty(&self.record).map_err(|e| e.to_string())?;
        write_private(&self.path, &bytes)
    }

    fn balance(&self) -> Result<u64, String> {
        let account = self.chain.accounts(&[self.address()])?.remove(0);
        Ok(account.map_or(0, |a| a.lamports))
    }

    fn status(&mut self) -> Result<Value, String> {
        let balance = self.balance()?;
        Ok(json!({
            "address": encode_key(&self.address()),
            "owner": self.record.owner,
            "balance": balance,
            "limits": self.record.limits,
            "nonce": self.record.nonce,
            "spent_today": self.record.spent,
            "lost_today": self.record.lost,
            "open_positions": self.record.costs.len(),
            "stopped": self.record.stopped,
        }))
    }

    /// Set once. Changing it means deleting the record file on the server.
    fn set_owner(&mut self, owner: String) -> Result<Value, String> {
        parse_key(&owner)?;
        match &self.record.owner {
            Some(current) if *current != owner => {
                return Err("the owner is already set and cannot be changed".into())
            }
            _ => self.record.owner = Some(owner),
        }
        self.save()?;
        Ok(json!({}))
    }

    fn set_limits(&mut self, limits: Limits, signature: Option<String>) -> Result<Value, String> {
        if self.record.limits.loosened_by(&limits) {
            let owner = self.record.owner.as_deref().ok_or("no owner is set")?;
            let owner = VerifyingKey::from_bytes(&parse_key(owner)?)
                .map_err(|_| "the owner address cannot sign")?;
            let signature = signature
                .and_then(|s| B64.decode(s).ok())
                .and_then(|b| Signature::from_slice(&b).ok())
                .ok_or("raising a limit needs the owner's signature")?;
            owner
                .verify_strict(
                    limits_message(&limits, self.record.nonce).as_bytes(),
                    &signature,
                )
                .map_err(|_| "the owner's signature does not match these limits")?;
        }
        self.record.limits = limits;
        self.record.nonce += 1;
        self.save()?;
        Ok(json!({}))
    }

    fn set_stopped(&mut self, stopped: bool) -> Result<Value, String> {
        self.record.stopped = stopped;
        self.save()?;
        Ok(json!({}))
    }

    fn held(&self, mint: &Pubkey) -> Result<u64, String> {
        let wallet = self.address();
        let keys = [
            associated_token_account(&wallet, &TOKEN, mint),
            associated_token_account(&wallet, &TOKEN_2022, mint),
        ];
        Ok(self
            .chain
            .accounts(&keys)?
            .iter()
            .flatten()
            .filter_map(|a| a.data.get(64..72))
            .map(|b| u64::from_le_bytes(b.try_into().expect("8 bytes")))
            .sum())
    }

    /// Bring each position's cost in line with what the chain says is still held.
    fn refresh_positions(&mut self) -> Result<(), String> {
        let mints: Vec<String> = self.record.costs.keys().cloned().collect();
        for mint in mints {
            let held = self.held(&parse_key(&mint)?)?;
            let cost = self.record.costs[&mint];
            if held >= cost.tokens || (held == 0 && now() < cost.bought_at + SETTLE_SECONDS) {
                continue;
            }
            if held == 0 {
                self.record.costs.remove(&mint);
            } else {
                let share = u128::from(cost.lamports) * u128::from(held) / u128::from(cost.tokens);
                let cost = self.record.costs.get_mut(&mint).expect("present");
                cost.lamports = share as u64;
                cost.tokens = held;
            }
        }
        Ok(())
    }

    /// Check the transaction against `swap` and the simulated chain, then sign it.
    fn sign_swap(&self, transaction: &str, swap: &Swap) -> Result<(Value, i128, i128), String> {
        let raw = B64
            .decode(transaction)
            .map_err(|_| "transaction is not base64")?;
        let mut tx = Transaction::parse(&raw)?;
        let keys = self.all_keys(&tx)?;
        check_instructions(&tx, &keys, &self.address(), swap)?;
        let before = self.chain.accounts(&keys)?;
        let after = self.chain.simulate(&raw, &keys)?;
        let outcome = check_outcome(&keys, &before, &after, &self.address(), swap)?;

        tx.signatures[0] = self.key.sign(&tx.message).to_bytes();
        let signed = json!({
            "transaction": B64.encode(tx.serialize()),
            "signature": encode_key(&tx.signatures[0]),
        });
        Ok((signed, outcome.lamports, outcome.tokens))
    }

    /// The transaction's own accounts plus those it loads from address lookup tables.
    fn all_keys(&self, tx: &Transaction) -> Result<Vec<Pubkey>, String> {
        let mut keys = tx.keys.clone();
        if tx.lookups.is_empty() {
            return Ok(keys);
        }
        let tables: Vec<Pubkey> = tx.lookups.iter().map(|l| l.table).collect();
        let accounts = self.chain.accounts(&tables)?;
        let mut readonly = Vec::new();
        for (lookup, account) in tx.lookups.iter().zip(accounts) {
            let data = account.ok_or("a lookup table is missing")?.data;
            let address = |i: &u8| -> Result<Pubkey, String> {
                let start = 56 + usize::from(*i) * 32;
                data.get(start..start + 32)
                    .map(|b| b.try_into().expect("32 bytes"))
                    .ok_or_else(|| "bad lookup table index".to_string())
            };
            for i in &lookup.writable {
                keys.push(address(i)?);
            }
            for i in &lookup.readonly {
                readonly.push(address(i)?);
            }
        }
        keys.extend(readonly);
        Ok(keys)
    }

    fn buy(
        &mut self,
        transaction: &str,
        mint: &str,
        lamports: u64,
        min_tokens: u64,
    ) -> Result<Value, String> {
        if self.record.owner.is_none() {
            return Err("no owner is set".into());
        }
        let key = parse_key(mint)?;
        self.refresh_positions()?;
        let state = WalletState {
            balance: self.balance()?,
            spent_today: self.record.spent,
            lost_today: self.record.lost,
            open_positions: self.record.costs.len() as u32,
            stopped: self.record.stopped,
        };
        check_buy(&self.record.limits, &state, lamports).map_err(|d| format!("{d:?}"))?;
        let held = self.held(&key)?;
        let (signed, spent, gained) = self.sign_swap(
            transaction,
            &Swap::Buy {
                mint: key,
                lamports,
                min_tokens,
            },
        )?;
        // Recorded before the signature leaves this process. A swap that then fails to land
        // still counts towards today's spending.
        let spent = u64::try_from(-spent).unwrap_or(0).max(lamports);
        self.record.spent = self.record.spent.saturating_add(spent);
        let cost = self.record.costs.entry(mint.to_string()).or_default();
        cost.lamports = cost.lamports.saturating_add(spent);
        cost.tokens = held.saturating_add(u64::try_from(gained).unwrap_or(0));
        cost.bought_at = now();
        self.save()?;
        Ok(signed)
    }

    /// Selling is never limited: getting out must always work.
    fn sell(
        &mut self,
        transaction: &str,
        mint: &str,
        tokens: u64,
        min_lamports: u64,
    ) -> Result<Value, String> {
        let key = parse_key(mint)?;
        self.refresh_positions()?;
        let held = self.held(&key)?;
        let (signed, received, _) = self.sign_swap(
            transaction,
            &Swap::Sell {
                mint: key,
                tokens,
                min_lamports,
            },
        )?;
        if let Some(cost) = self.record.costs.get(mint) {
            let part =
                u128::from(cost.lamports) * u128::from(tokens.min(held)) / u128::from(held.max(1));
            let loss = (part as u64).saturating_sub(u64::try_from(received).unwrap_or(0));
            self.record.lost = self.record.lost.saturating_add(loss);
        }
        self.save()?;
        Ok(signed)
    }

    /// Money only ever goes back to the owner.
    fn withdraw(&mut self, lamports: u64) -> Result<Value, String> {
        let owner = parse_key(self.record.owner.as_deref().ok_or("no owner is set")?)?;
        let balance = self.balance()?;
        if lamports == 0 || lamports.saturating_add(BASE_FEE) > balance {
            return Err("not enough SOL in the trading wallet".into());
        }
        let mut message = vec![1, 0, 1, 3];
        message.extend_from_slice(&self.address());
        message.extend_from_slice(&owner);
        message.extend_from_slice(&SYSTEM);
        message.extend_from_slice(&self.chain.latest_blockhash()?);
        message.extend_from_slice(&[1, 2, 2, 0, 1, 12, 2, 0, 0, 0]);
        message.extend_from_slice(&lamports.to_le_bytes());
        let mut tx = vec![1];
        tx.extend_from_slice(&self.key.sign(&message).to_bytes());
        tx.extend_from_slice(&message);
        Ok(json!({"signature": self.chain.send(&tx)?}))
    }
}
