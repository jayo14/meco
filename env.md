# Environment variables

Copy `.env.example` to `.env` and fill it in. Never commit `.env` or paste keys into chat.
Anything not listed under "Required" has a working default.

## Required
| Variable | What to put | Where to get it |
|----------|-------------|-----------------|
| `API_AUTH_TOKEN` | Your server password and setup code | Run `openssl rand -hex 32` |
| `SOLANA_RPC_URL` | `https://mainnet.helius-rpc.com/?api-key=KEY` | Free key: https://dashboard.helius.dev |
| `SOLANA_WS_URL` | `wss://mainnet.helius-rpc.com/?api-key=KEY` | Same Helius key |
| `SOLANA_RPC_FALLBACK_URLS` | `https://solana-mainnet.g.alchemy.com/v2/KEY` | Free app on Solana mainnet: https://dashboard.alchemy.com |
| `JUPITER_API_KEY` | API key | Free: https://developers.jup.ag |

## AI models (optional: without them the rules decide alone)
You can also enter the provider, models and key in the web app; that takes precedence.
The Telegram group bot's token (from @BotFather) is entered there too, not in `.env`.

| Variable | What to put | Where to get it |
|----------|-------------|-----------------|
| `MECO_LLM_PROVIDER` | `openai` (any OpenAI-compatible host) | - |
| `MECO_LLM_API_BASE` | e.g. `https://openrouter.ai/api/v1` or `https://api.groq.com/openai/v1` | Your host's API docs |
| `MECO_LLM_API_KEY` | API key | https://openrouter.ai/keys or https://console.groq.com/keys |
| `MECO_LLM_MODEL` | Default model ID | Your host's model list |
| `MECO_LLM_MODEL_FAST` | Quick model for analysts | Same list |
| `MECO_LLM_MODEL_STRONG` | Best model for critic and orchestrator | Same list |
| `MECO_LLM_RPM` | Calls per minute (20) | Your plan's rate limit |
| `MECO_LLM_DAILY_CALLS` | Calls per day (1000, 0 = no limit) | Your choice |
| `MECO_LLM_DAILY_TOKENS` | Tokens per day (1000000, 0 = no limit) | Your choice |

## Telegram reader (optional: reads channels with your own account)
| Variable | What to put | Where to get it |
|----------|-------------|-----------------|
| `TELEGRAM_API_ID` | Number | https://my.telegram.org, "API development tools" |
| `TELEGRAM_API_HASH` | String | Same page |
| `TELEGRAM_CHANNELS` | Chat IDs, comma-separated | Start the reader; ignored chats are logged with their `chat_id` |
| `TELEGRAM_SESSION_NAME` | `meco` | Leave as is (Docker sets its own) |

## Trading (practice mode)
| Variable | Default | Meaning |
|----------|---------|---------|
| `ENABLE_PIPELINE` | `true` | Decide and trade automatically |
| `ENABLE_PAPER_TRADING` | `true` | Practice trades, no real money |
| `PAPER_STARTING_CAPITAL_USD` | `10000` | Practice balance |
| `ENABLE_SELL_CHECK` | `true` | Only buy what can be sold back |
| `SELL_CHECK_PROBE_SOL` | `0.05` | Size used for that check |
| `MAX_ROUND_TRIP_LOSS_PCT` | `15` | Reject if buy then sell loses more |
| `PIPELINE_DECISION_INTERVAL` | `10` | Seconds between decision rounds |
| `PIPELINE_MONITOR_INTERVAL` | `2` | Seconds between exit checks |
| `PIPELINE_BATCH_SIZE` | `5` | Tokens per round |
| `PIPELINE_MAX_TOKEN_AGE_SECONDS` | `21600` | Ignore older launches |

## Real money (optional; see docs/DEPLOY.md)
In `.env`:

| Variable | Default | Meaning |
|----------|---------|---------|
| `LIVE_TRADING` | `false` | `true` trades real money, once practice has earned it |
| `LIVE_WITHOUT_PRACTICE_RECORD` | `false` | `true` skips that requirement |
| `SIGNER_SOCKET` | empty | `/run/signer/miko.sock` with Docker |
| `LIVE_BUY_SLIPPAGE_BPS` | `1000` | Worst price accepted when buying (1000 = 10%) |
| `LIVE_SELL_SLIPPAGE_BPS` | `2000` | Same for selling; wider so exits get through |

In `signer.env` (copy `signer.env.example`; only the signer reads it):

| Variable | What to put | Where to get it |
|----------|-------------|-----------------|
| `SIGNER_PASSPHRASE` | 16+ characters, kept safe | `openssl rand -hex 32` |
| `SOLANA_RPC_URL` | RPC address with your key | Same Helius account |

## Feeds
| Variable | Default | Where to get it |
|----------|---------|-----------------|
| `ENABLE_PUMPPORTAL_DISCOVERY` | `true` | Public, no key |
| `PUMPPORTAL_WS_URL` | `wss://pumpportal.fun/api/data` | Public |
| `ENABLE_SOLANA_RPC_DISCOVERY` | keep `false` | It burns free RPC credits |
| `SOLANA_RPC_RPS` | `8` | Your RPC plan's limit |
| `ENABLE_RSS_SOCIAL` / `RSS_FEEDS` | `true` | Any RSS URLs |
| `ENABLE_TELEGRAM_SOCIAL` | `true` | - |
| `ENABLE_X_SOCIAL` / `X_API_BEARER_TOKEN` | `false` | Paid: https://developer.x.com |
| `SOCIAL_POLL_INTERVAL` | `60` | Seconds |

## Server
| Variable | Default | Meaning |
|----------|---------|---------|
| `APP_ENV` / `LOG_LEVEL` / `APP_NAME` | `production` / `INFO` / `meco` | - |
| `DATABASE_URL` | local Postgres | Docker sets it for you |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_RECYCLE`, `DB_POOL_TIMEOUT`, `DB_POOL_PRE_PING` | see `.env.example` | Database pool |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Keep it private; reach it over an SSH tunnel |
| `CORS_ALLOWED_ORIGINS` | localhost | Web addresses allowed to call the API |
| `DISCOVERY_WS_HEARTBEAT_INTERVAL`, `DISCOVERY_RECONNECT_MIN_DELAY`, `DISCOVERY_RECONNECT_MAX_DELAY` | `30`, `1`, `60` | Reconnect timing |
