//! Spending limits, enforced by the signer itself so nothing upstream can exceed them.
//! All amounts are lamports (1 SOL = 1_000_000_000).

pub const LAMPORTS_PER_SOL: u64 = 1_000_000_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct Limits {
    pub max_per_trade: u64,
    pub max_daily_spend: u64,
    pub max_daily_loss: u64,
    pub max_open_positions: u32,
    /// Never spent, so there is always enough to pay the fees of a sell.
    pub fee_reserve: u64,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            max_per_trade: LAMPORTS_PER_SOL / 20,
            max_daily_spend: LAMPORTS_PER_SOL / 2,
            max_daily_loss: LAMPORTS_PER_SOL * 3 / 20,
            max_open_positions: 3,
            fee_reserve: LAMPORTS_PER_SOL / 50,
        }
    }
}

impl Limits {
    /// Does moving to `new` let more money be risked? That needs the owner's signature.
    pub fn loosened_by(&self, new: &Limits) -> bool {
        new.max_per_trade > self.max_per_trade
            || new.max_daily_spend > self.max_daily_spend
            || new.max_daily_loss > self.max_daily_loss
            || new.max_open_positions > self.max_open_positions
            || new.fee_reserve < self.fee_reserve
    }
}

/// What the signer knows about the wallet at the moment of a request.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct WalletState {
    pub balance: u64,
    pub spent_today: u64,
    pub lost_today: u64,
    pub open_positions: u32,
    pub stopped: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Denial {
    Stopped,
    ZeroAmount,
    OverTradeLimit,
    OverDailySpend,
    DailyLossReached,
    TooManyPositions,
    InsufficientBalance,
}

/// May `amount` be spent on a new position? Sells are never limited: exiting must always work.
pub fn check_buy(limits: &Limits, state: &WalletState, amount: u64) -> Result<(), Denial> {
    if state.stopped {
        return Err(Denial::Stopped);
    }
    if amount == 0 {
        return Err(Denial::ZeroAmount);
    }
    if amount > limits.max_per_trade {
        return Err(Denial::OverTradeLimit);
    }
    if state.lost_today >= limits.max_daily_loss {
        return Err(Denial::DailyLossReached);
    }
    if state.spent_today.saturating_add(amount) > limits.max_daily_spend {
        return Err(Denial::OverDailySpend);
    }
    if state.open_positions >= limits.max_open_positions {
        return Err(Denial::TooManyPositions);
    }
    if amount.saturating_add(limits.fee_reserve) > state.balance {
        return Err(Denial::InsufficientBalance);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const SOL: u64 = LAMPORTS_PER_SOL;

    fn funded() -> WalletState {
        WalletState {
            balance: SOL,
            ..WalletState::default()
        }
    }

    fn buy(state: WalletState, amount: u64) -> Result<(), Denial> {
        check_buy(&Limits::default(), &state, amount)
    }

    #[test]
    fn allows_a_trade_exactly_at_the_limit() {
        assert_eq!(buy(funded(), SOL / 20), Ok(()));
    }

    #[test]
    fn denies_each_broken_limit() {
        let cases = [
            (
                WalletState {
                    stopped: true,
                    ..funded()
                },
                1,
                Denial::Stopped,
            ),
            (funded(), 0, Denial::ZeroAmount),
            (funded(), SOL / 20 + 1, Denial::OverTradeLimit),
            (
                WalletState {
                    lost_today: SOL,
                    ..funded()
                },
                1,
                Denial::DailyLossReached,
            ),
            (
                WalletState {
                    spent_today: SOL / 2,
                    ..funded()
                },
                1,
                Denial::OverDailySpend,
            ),
            (
                WalletState {
                    spent_today: u64::MAX,
                    ..funded()
                },
                1,
                Denial::OverDailySpend,
            ),
            (
                WalletState {
                    open_positions: 3,
                    ..funded()
                },
                1,
                Denial::TooManyPositions,
            ),
            (
                WalletState {
                    balance: SOL / 50,
                    ..funded()
                },
                1,
                Denial::InsufficientBalance,
            ),
        ];
        for (state, amount, expected) in cases {
            assert_eq!(buy(state, amount), Err(expected), "{state:?} {amount}");
        }
    }
}
