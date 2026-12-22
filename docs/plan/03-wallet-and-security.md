# 3. Phantom, money and security

## How Phantom connects
A server cannot sign with your Phantom wallet. Phantom's auto-confirm is limited to supported
apps, two hours and ten transactions a minute, with your browser open. So:

1. **Phantom is your identity.** You log in by signing a message (Sign-In With Solana).
2. **Miko has its own trading wallet**, created by the signer on your server.
3. **You add money** by approving one transfer from Phantom to that wallet.
4. **Withdraw** sends funds only to your Phantom address, which the signer stores at setup.

The most Miko can ever lose is what you put in the trading wallet. Never give Miko your Phantom
seed phrase; nothing in the product asks for it.

No on-chain program (smart contract) in this version: it would need an audit, and the separate
wallet already caps the loss. Revisit only if other people will use Miko with their own money.

## The signer (Rust)
- The only process with the key. Encrypted at rest; passphrase from the server environment.
- Listens on a private Unix socket. No public port.
- Accepts an order intent, fetches and builds the swap itself or decodes and verifies the
  transaction: allowed programs only, this wallet as payer, no unexpected transfers or approvals.
- Enforces limits **itself**, so a bug or a hijacked agent upstream cannot exceed them.

## Your limits
| Limit | Starting default |
|-------|------------------|
| Max per trade | 0.05 SOL |
| Max spend per day | 0.5 SOL |
| Stop for the day at loss of | 0.15 SOL |
| Max open positions | 3 |
| Always keep for fees | 0.02 SOL |
| Slippage ceiling | set per venue, never unbounded |

Lowering a limit applies at once. Raising one needs a fresh Phantom signature.
**Stop** halts buying and survives restarts. **Sell everything** is a separate button.

## Going live
Live mode unlocks when paper trading on fresh data shows, after all costs, at least 200 trades
over 7+ days with positive expectancy, and drawdown inside your limit. You can override this as
owner: the screen states that past data showed a loss, you type a confirmation, and the signer
limits still apply.

## Security requirements
- Auth required for every endpoint except liveness; fails closed. Short sessions, CSRF
  protection, exact CORS origins, rate limits, TLS through a reverse proxy, bind to localhost.
- Secrets never in logs, API responses or the repo. Telegram session file is mode 0600
  (it grants access to your account).
- Telegram text and token metadata are attacker-controlled: they never reach a tool call or a
  limit, and the UI renders them as plain text.
- Token safety before buy: mint and freeze authority, Token-2022 extensions, holder
  concentration excluding pools, deployer history, and a sell quote/simulation.
- Pinned dependencies with `pip-audit`, `cargo audit` and `npm audit` in CI.
- Every order, limit change and login is recorded in an append-only audit log.
