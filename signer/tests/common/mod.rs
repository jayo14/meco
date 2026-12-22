//! A chain held in memory.
#![allow(dead_code)] // each test file uses a different part

use std::cell::RefCell;
use std::collections::HashMap;
use std::rc::Rc;

use miko_signer::chain::{Account, Chain};
use miko_signer::solana::*;

#[derive(Default)]
pub struct World {
    pub now: HashMap<Pubkey, Account>,
    /// What simulation reports for accounts it changes.
    pub then: HashMap<Pubkey, Option<Account>>,
    pub sent: Vec<Vec<u8>>,
}

#[derive(Clone, Default)]
pub struct FakeChain(pub Rc<RefCell<World>>);

impl Chain for FakeChain {
    fn accounts(&self, keys: &[Pubkey]) -> Result<Vec<Option<Account>>, String> {
        let world = self.0.borrow();
        Ok(keys.iter().map(|k| world.now.get(k).cloned()).collect())
    }
    fn simulate(&self, _tx: &[u8], keys: &[Pubkey]) -> Result<Vec<Option<Account>>, String> {
        let world = self.0.borrow();
        Ok(keys
            .iter()
            .map(|k| match world.then.get(k) {
                Some(changed) => changed.clone(),
                None => world.now.get(k).cloned(),
            })
            .collect())
    }
    fn latest_blockhash(&self) -> Result<Pubkey, String> {
        Ok([9; 32])
    }
    fn send(&self, tx: &[u8]) -> Result<String, String> {
        self.0.borrow_mut().sent.push(tx.to_vec());
        Ok("sent".into())
    }
}

pub fn sol(lamports: u64) -> Account {
    Account {
        lamports,
        owner: SYSTEM,
        data: vec![],
    }
}

pub fn token(mint: Pubkey, owner: Pubkey, amount: u64) -> Account {
    let mut data = vec![0; 165];
    data[..32].copy_from_slice(&mint);
    data[32..64].copy_from_slice(&owner);
    data[64..72].copy_from_slice(&amount.to_le_bytes());
    data[108] = 1; // initialised
    Account {
        lamports: 2_039_280,
        owner: TOKEN,
        data,
    }
}
