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

After pulling: run `alembic upgrade head` and set `API_AUTH_TOKEN`, or operator actions stay off.

## Honest expectation for Dec 31
Autonomous **practice** trading with a usable web client is achievable. Live trading with tiny
caps is possible but tight. Profit is not something the schedule can deliver: by Dec 31 there will
be only about a week of new data.

## Needed from you
1. A VPS (collection must not stop when a laptop sleeps). Start it early: data is the bottleneck.
2. A paid Solana RPC (for example Helius) and a Jupiter API key.
3. Your LLM key(s) and a daily spend cap.
4. The Telegram channels to watch, and the group for reports.
5. A small amount of SOL you are prepared to lose entirely, when Batch 5 lands.

## Engineering rules
One reason to change per module; depend on ports; no abstraction without a second use; no
duplicated paths (merge `signals` into `tokens` in Batch 2); ruff clean on every touched file;
every bug fix ships with a test.
