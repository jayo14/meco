# 6. Batches to New Year

Each batch ends with tests passing and something you can run. Dates are targets.

| Batch | Dates | Delivers | Done when |
|-------|-------|----------|-----------|
| 1. Safe base | Dec 21-22 | Defects 1-3, 6, 8, 9; signer spending policy | Tests prove each fix |
| 2. Safety and speed | Dec 23-24 | Defects 4, 5, 7, 11; multi-channel source scoring; VPS running paper 24/7 | Fresh data flowing nonstop |
| 3. Agents and BYOK | Dec 25 | Provider port, per-role models, orchestrator and critic, fast/slow paths | LLM can only veto or shrink |
| 4. Web client | Dec 26-27 | Login, onboarding, Home, Trades, Calls, Limits, Telegram bot | A new user finishes setup unaided |
| 5. Live execution | Dec 28-29 | Signer signing, Jupiter venue, deposit/withdraw, reconciliation | Devnet transfers and tiny mainnet round trip pass |
| 6. Learning and release | Dec 30-31 | Nightly training, shadow model, security review, backups, runbook | Restore and kill-switch drills pass |

Later: arbitrage, LLM fine-tuning, multiple users, on-chain vault.

**Batch 1 is done.** The signer crate holds only the spending rules so far: no keys, no signing.

**Batch 2 code is done** (2026-12-21). Still to do by you: start it on the VPS
([DEPLOY.md](../DEPLOY.md)). Merging the `signals` and `tokens` paths moved to Batch 6: it is a
data migration that changes no behaviour, so it should not delay data collection.

After pulling: run `alembic upgrade head` and set `API_AUTH_TOKEN`, or operator actions stay off.

**Batch 3 is done** (2026-12-21). Models run beside the decision, never before it. Only the
OpenAI-compatible provider is built; an Anthropic one waits until it is needed. Encrypted key
storage moves to Batch 4, with the settings screen. The daily limits count calls and tokens, not
money, and reset on restart.

**Batch 4 is done** (2026-12-21). Sign-in, setup, Home, Trades, Calls, Limits, Settings and the
group bot, in practice mode. Limits are in US dollars until the trading wallet exists; Batch 5
adds the SOL limits in the signer, and the wallet and Money screens. Still to do: an append-only
audit log of logins and limit changes (with Batch 5).

**Batch 5 is done** (2026-12-22). The signer, real swaps through Jupiter, restart reconciliation,
the Money screen and the audit log. Differences from the plan: live trading is switched on with
`LIVE_TRADING=true` on the server, not by a confirmation screen; devnet was not reachable, so it is
tested against a stand-in chain and recorded Jupiter transactions. Not yet done: one tiny round trip
on mainnet with the owner's SOL, and a real Phantom deposit.

**Batch 6 is done** (2026-12-22). Learning from every judged coin with a filter that must earn the
right to block, Stop wired through to the signer, a security pass, CI, daily backups and a runbook.
The restore and kill-switch drills pass in tests; run both once on the VPS. Not done: merging the
`signals` and `tokens` paths (a data migration with no change in behaviour, too risky this close to
release).

## Honest expectation for Dec 31
Autonomous **practice** trading with a usable web client is achievable. Live trading with tiny
caps is possible but tight. Profit is not something the schedule can deliver: by Dec 31 there will
be only about a week of new data.

## Needed from you
1. A VPS (collection must not stop when a laptop sleeps). Start it early: data is the bottleneck.
2. A free Solana RPC key and a free Jupiter API key (no paid plan needed to start; see below).
3. Your LLM key(s) and a daily spend cap.
4. The Telegram channels to watch, and the group for reports.
5. A small amount of SOL you are prepared to lose entirely, when Batch 5 lands.

## Running on free tiers (checked 2026-12-21)
| Service | Free allowance | Used for |
|---------|----------------|----------|
| Helius | 1M credits a month, 10 requests/s, 1 send/s | Main RPC |
| Alchemy | 30M compute units a month | Backup RPC |
| Jupiter | 1 request/s, separate 50/s for `/execute` | Swaps and batch prices |

- 1M credits is about 33,000 a day, so prices come from DexScreener and Jupiter, not the RPC.
- Set `ENABLE_SOLANA_RPC_DISCOVERY=false`: it fetches a transaction for every launch and would
  use up the allowance. PumpPortal already covers launches.
- Swaps are sent through Jupiter `/execute`, which lands them without our RPC.
- RPC calls are rate limited per provider and fail over automatically. Pay only if real limits are hit.

## Engineering rules
One reason to change per module; depend on ports; no abstraction without a second use; no
duplicated paths (merge `signals` into `tokens` in Batch 2); ruff clean on every touched file;
every bug fix ships with a test.
