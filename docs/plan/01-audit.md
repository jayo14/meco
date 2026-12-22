# 1. Where Miko is today (audit, 2026-12-21)

## Works
- 174 tests pass; the dashboard builds; `npm audit` reports 0 vulnerabilities.
- Loop: discover -> enrich -> agents -> deterministic decision -> risk gateway -> **paper** trade -> monitor.
- Telegram listener, DexScreener price tracking, research/backtest tooling, champion/challenger gate.

## The finding that matters most
The repo's own research (`research/reports/executive_summary.md`, 311 clean signals, 2-5 Oct 2026):

- No tested strategy made money, in-sample or out-of-sample.
- Still negative with **zero** fees and slippage: the signal arrives too late.
- Median price peaks about 2 minutes after the call; the median token is down 22% at 15 minutes.

So no architecture can promise profit. It has to be found and proven on fresh data first.

## Gaps against the goal
No wallet, no signing, no live execution, no Phantom connect, no user login, no onboarding,
no model training loop connected to decisions.

## Defects found by reading the code

| # | Severity | Defect |
|---|----------|--------|
| 1 | Critical | Operator auth is skipped when `API_AUTH_TOKEN` is empty, and the API binds `0.0.0.0` |
| 2 | Critical | Emergency stop and pause flags live only in memory; a restart clears them |
| 3 | High | Token-2022 extensions are parsed at the wrong offset with wrong type ids: permanent delegate and transfer fee go undetected |
| 4 | High | Deployer holding never matches (token accounts compared with wallet address); pool accounts count as holders |
| 5 | High | `deployer_intelligence` is never passed to the decision engine, so the malicious deployer rule cannot fire |
| 6 | High | When the LLM call fails, a mock returns invented findings with 0.85 confidence into real decisions |
| 7 | High | Nothing checks that a token can be sold (honeypot flag is never computed) |
| 8 | Medium | Health endpoint returns raw RPC errors, which can include the RPC URL and its API key, without auth |
| 9 | Medium | Address parser has no word boundaries: it can cut a "token address" out of a transaction signature |
| 10 | Medium | Read endpoints are unauthenticated |
| 11 | Medium | Exits are checked every 15s by polling, while the typical peak is at about 120s |
| 12 | Low | 362 ruff errors; two parallel data paths (`signals` and `tokens`) |

## Status (2026-12-21)
Fixed with tests: 1, 2, 3, 4, 5, 6, 8, 9, 11. Open: 10 (Batch 4), 12 (Batch 6).

7 is partly fixed: an entry needs a working Jupiter buy and sell route, which is not a full
on-chain sell simulation (that comes with the signer in Batch 5).

Also found and fixed in Batch 2: holder balances were read in the wrong response shape, so holder
data was always empty against a real RPC; and RPC URLs with API keys could reach the logs.
