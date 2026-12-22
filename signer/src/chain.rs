//! The signer's own view of the chain. It never trusts the caller's.

use std::time::Duration;

use base64::{engine::general_purpose::STANDARD as B64, Engine};
use serde_json::{json, Value};

use crate::solana::{encode_key, parse_key, Pubkey};

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Account {
    pub lamports: u64,
    pub owner: Pubkey,
    pub data: Vec<u8>,
}

pub trait Chain {
    fn accounts(&self, keys: &[Pubkey]) -> Result<Vec<Option<Account>>, String>;
    /// The state `keys` would have after the unsigned transaction ran. Errors if it would fail.
    fn simulate(&self, tx: &[u8], keys: &[Pubkey]) -> Result<Vec<Option<Account>>, String>;
    fn latest_blockhash(&self) -> Result<Pubkey, String>;
    fn send(&self, tx: &[u8]) -> Result<String, String>;
}

pub struct Rpc {
    url: String,
    agent: ureq::Agent,
}

impl Rpc {
    pub fn new(url: String) -> Self {
        let agent = ureq::AgentBuilder::new()
            .timeout(Duration::from_secs(8))
            .build();
        Self { url, agent }
    }

    fn call(&self, method: &str, params: Value) -> Result<Value, String> {
        let body = json!({"jsonrpc": "2.0", "id": 1, "method": method, "params": params});
        // Errors must not carry the URL: it holds the API key.
        let reply: Value = self
            .agent
            .post(&self.url)
            .send_json(body)
            .map_err(|_| format!("RPC {method} failed"))?
            .into_json()
            .map_err(|_| format!("RPC {method} sent an unreadable reply"))?;
        match reply.get("result") {
            Some(result) => Ok(result.clone()),
            None => Err(format!(
                "RPC {method}: {}",
                reply["error"]["message"].as_str().unwrap_or("error")
            )),
        }
    }
}

fn account(value: &Value) -> Result<Option<Account>, String> {
    if value.is_null() {
        return Ok(None);
    }
    let bad = || "RPC sent a bad account".to_string();
    Ok(Some(Account {
        lamports: value["lamports"].as_u64().ok_or_else(bad)?,
        owner: parse_key(value["owner"].as_str().ok_or_else(bad)?)?,
        data: B64
            .decode(value["data"][0].as_str().ok_or_else(bad)?)
            .map_err(|_| bad())?,
    }))
}

fn accounts_in(value: &Value, expected: usize) -> Result<Vec<Option<Account>>, String> {
    let list = value.as_array().ok_or("RPC sent no accounts")?;
    if list.len() != expected {
        return Err("RPC sent the wrong number of accounts".into());
    }
    list.iter().map(account).collect()
}

impl Chain for Rpc {
    fn accounts(&self, keys: &[Pubkey]) -> Result<Vec<Option<Account>>, String> {
        let addresses: Vec<String> = keys.iter().map(|k| encode_key(k)).collect();
        let result = self.call(
            "getMultipleAccounts",
            json!([addresses, {"encoding": "base64", "commitment": "confirmed"}]),
        )?;
        accounts_in(&result["value"], keys.len())
    }

    fn simulate(&self, tx: &[u8], keys: &[Pubkey]) -> Result<Vec<Option<Account>>, String> {
        let addresses: Vec<String> = keys.iter().map(|k| encode_key(k)).collect();
        let result = self.call(
            "simulateTransaction",
            json!([B64.encode(tx), {
                "encoding": "base64",
                "commitment": "confirmed",
                "sigVerify": false,
                "replaceRecentBlockhash": true,
                "accounts": {"encoding": "base64", "addresses": addresses},
            }]),
        )?;
        let value = &result["value"];
        if !value["err"].is_null() {
            return Err(format!("the transaction would fail: {}", value["err"]));
        }
        accounts_in(&value["accounts"], keys.len())
    }

    fn latest_blockhash(&self) -> Result<Pubkey, String> {
        let result = self.call("getLatestBlockhash", json!([{"commitment": "confirmed"}]))?;
        parse_key(result["value"]["blockhash"].as_str().unwrap_or_default())
    }

    fn send(&self, tx: &[u8]) -> Result<String, String> {
        let result = self.call(
            "sendTransaction",
            json!([B64.encode(tx), {"encoding": "base64"}]),
        )?;
        Ok(result.as_str().unwrap_or_default().to_string())
    }
}
