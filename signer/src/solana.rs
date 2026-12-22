//! The few pieces of Solana's wire format the signer needs, without the Solana SDK.

use curve25519_dalek::edwards::CompressedEdwardsY;
use sha2::{Digest, Sha256};

pub type Pubkey = [u8; 32];

pub const fn lit(text: &str) -> Pubkey {
    // Base58 decoding at compile time, so program ids read as they do everywhere else.
    const ALPHABET: &[u8] = b"123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
    let text = text.as_bytes();
    let mut out = [0u8; 32];
    let mut i = 0;
    while i < text.len() {
        let mut value = 0;
        while ALPHABET[value] != text[i] {
            value += 1;
        }
        let mut carry = value as u32;
        let mut j = 32;
        while j > 0 {
            j -= 1;
            carry += out[j] as u32 * 58;
            out[j] = carry as u8;
            carry >>= 8;
        }
        i += 1;
    }
    out
}

pub const SYSTEM: Pubkey = [0; 32];
pub const COMPUTE_BUDGET: Pubkey = lit("ComputeBudget111111111111111111111111111111");
pub const TOKEN: Pubkey = lit("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA");
pub const TOKEN_2022: Pubkey = lit("TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb");
pub const ATA: Pubkey = lit("ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL");
pub const JUPITER: Pubkey = lit("JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4");
pub const WRAPPED_SOL: Pubkey = lit("So11111111111111111111111111111111111111112");

pub fn parse_key(text: &str) -> Result<Pubkey, String> {
    bs58::decode(text)
        .into_vec()
        .ok()
        .and_then(|bytes| bytes.try_into().ok())
        .ok_or_else(|| "not a Solana address".to_string())
}

pub fn encode_key(key: &[u8]) -> String {
    bs58::encode(key).into_string()
}

/// The associated token account of `owner` for `mint` under `token_program`.
pub fn associated_token_account(owner: &Pubkey, token_program: &Pubkey, mint: &Pubkey) -> Pubkey {
    for bump in (0..=255u8).rev() {
        let hash: Pubkey = Sha256::new()
            .chain_update(owner)
            .chain_update(token_program)
            .chain_update(mint)
            .chain_update([bump])
            .chain_update(ATA)
            .chain_update(b"ProgramDerivedAddress")
            .finalize()
            .into();
        // A program address must not be a point on the curve.
        if CompressedEdwardsY(hash).decompress().is_none() {
            return hash;
        }
    }
    unreachable!("no off-curve address exists for these seeds")
}

#[derive(Debug, Clone)]
pub struct Instruction {
    pub program: usize,
    pub accounts: Vec<usize>,
    pub data: Vec<u8>,
}

#[derive(Debug, Clone)]
pub struct Lookup {
    pub table: Pubkey,
    pub writable: Vec<u8>,
    pub readonly: Vec<u8>,
}

#[derive(Debug, Clone)]
pub struct Transaction {
    pub signatures: Vec<[u8; 64]>,
    /// The bytes that get signed.
    pub message: Vec<u8>,
    pub required_signatures: u8,
    pub keys: Vec<Pubkey>,
    pub instructions: Vec<Instruction>,
    pub lookups: Vec<Lookup>,
}

struct Reader<'a>(&'a [u8]);

impl<'a> Reader<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8], String> {
        if n > self.0.len() {
            return Err("transaction is truncated".into());
        }
        let (head, tail) = self.0.split_at(n);
        self.0 = tail;
        Ok(head)
    }

    fn byte(&mut self) -> Result<u8, String> {
        Ok(self.take(1)?[0])
    }

    /// Solana's compact-u16 length prefix.
    fn length(&mut self) -> Result<usize, String> {
        let mut value = 0usize;
        for shift in [0, 7, 14] {
            let byte = self.byte()?;
            value |= usize::from(byte & 0x7f) << shift;
            if byte & 0x80 == 0 {
                return Ok(value);
            }
        }
        Err("bad length prefix".into())
    }

    fn bytes(&mut self) -> Result<Vec<u8>, String> {
        let n = self.length()?;
        Ok(self.take(n)?.to_vec())
    }

    fn array<const N: usize>(&mut self) -> Result<[u8; N], String> {
        Ok(self.take(N)?.try_into().expect("length checked"))
    }
}

impl Transaction {
    pub fn parse(raw: &[u8]) -> Result<Self, String> {
        let mut r = Reader(raw);
        let signatures = (0..r.length()?)
            .map(|_| r.array::<64>())
            .collect::<Result<Vec<_>, _>>()?;
        let message = r.0.to_vec();

        let mut first = r.byte()?;
        let versioned = first & 0x80 != 0;
        if versioned {
            if first != 0x80 {
                return Err("unsupported transaction version".into());
            }
            first = r.byte()?;
        }
        let required_signatures = first;
        r.take(2)?; // read-only counts
        let keys = (0..r.length()?)
            .map(|_| r.array::<32>())
            .collect::<Result<Vec<_>, _>>()?;
        r.take(32)?; // recent blockhash
        let instructions = (0..r.length()?)
            .map(|_| {
                Ok(Instruction {
                    program: usize::from(r.byte()?),
                    accounts: r.bytes()?.into_iter().map(usize::from).collect(),
                    data: r.bytes()?,
                })
            })
            .collect::<Result<Vec<_>, String>>()?;
        let lookups = if versioned {
            (0..r.length()?)
                .map(|_| {
                    Ok(Lookup {
                        table: r.array()?,
                        writable: r.bytes()?,
                        readonly: r.bytes()?,
                    })
                })
                .collect::<Result<Vec<_>, String>>()?
        } else {
            Vec::new()
        };
        if !r.0.is_empty() || signatures.len() != usize::from(required_signatures) {
            return Err("malformed transaction".into());
        }
        Ok(Self {
            signatures,
            message,
            required_signatures,
            keys,
            instructions,
            lookups,
        })
    }

    pub fn serialize(&self) -> Vec<u8> {
        let mut out = vec![self.signatures.len() as u8];
        for signature in &self.signatures {
            out.extend_from_slice(signature);
        }
        out.extend_from_slice(&self.message);
        out
    }
}
