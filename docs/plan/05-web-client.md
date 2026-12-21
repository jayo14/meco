# 5. Web client

For someone who has never traded from a terminal. Plain words; your own design replaces the look
later, so screens only use the typed API client.

## First run (wizard, resumable)
1. Connect Phantom and sign in.
2. Create the trading wallet.
3. Set limits (defaults pre-filled, explained in one line each).
4. Add your AI key (optional; "Test" button).
5. Connect Telegram: add the Miko bot to your group (guided), or link a channel reader.
6. Start in **Practice mode**.

## Screens
| Screen | Answers | Main actions |
|--------|---------|--------------|
| Home | Am I up or down? Is Miko running? | Start, **Stop** (always visible) |
| Trades | What is open and closed, live P&L, why | Sell one, sell all |
| Calls | Which contracts arrived, what Miko decided and why | Open details |
| Money | Trading wallet balance | Add, withdraw |
| Limits | What Miko may risk | Edit |
| Settings | AI key, Telegram, notifications | Test, save |
| Advanced | Today's research and agent views | Read |

Practice and Live look clearly different. Every trade links to its transaction. Updates come over
the existing server-sent events stream.

## Telegram
In your group the bot reads contract addresses and posts entries, exits and daily results.
Commands: `/status`, `/stop`. Only your linked Telegram user ID can command it; `/start` for live
trading happens in the web client only. A bot can only read a group it was added to (with privacy
mode off); for channels you do not administer, the existing user-account listener stays.

## API (under `/api`)
`auth/nonce`, `auth/verify`, `onboarding`, `wallet`, `wallet/deposit-tx`, `wallet/withdraw`,
`limits`, `bot/start`, `bot/stop`, `bot/sell-all`, `trades`, `calls`, `settings/llm`,
`settings/telegram`, `stream/events`.
