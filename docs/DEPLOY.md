# Run Miko on a VPS

Practice mode only: no wallet and no real money.

You need Docker with the compose plugin, and about 2 GB of RAM.

## 1. Get the code and configure it
```bash
git clone https://github.com/jayo14/meco.git && cd meco
git checkout claude/beautiful-noether-humyvp
cp .env.example .env && chmod 600 .env
openssl rand -hex 32   # use this as API_AUTH_TOKEN
```

Fill in `.env` on the server. Never paste keys into a chat.

| Setting | Value |
|---------|-------|
| `API_AUTH_TOKEN` | the random string above |
| `SOLANA_RPC_URL` | `https://mainnet.helius-rpc.com/?api-key=YOUR_KEY` |
| `SOLANA_RPC_FALLBACK_URLS` | `https://solana-mainnet.g.alchemy.com/v2/YOUR_KEY` |
| `SOLANA_WS_URL` | `wss://mainnet.helius-rpc.com/?api-key=YOUR_KEY` |
| `JUPITER_API_KEY` | free key from developers.jup.ag |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | from my.telegram.org |
| `TELEGRAM_CHANNELS` | channel or group IDs, comma-separated |
| `MECO_LLM_PROVIDER`, `_API_BASE`, `_MODEL`, `_API_KEY` | `openai` for any OpenAI-compatible host |

## 2. Sign in to Telegram once
```bash
docker compose build
docker compose run --rm telegram
```
Enter your phone number and the code, wait for it to start listening, then press Ctrl+C.

To find a channel's ID, leave `TELEGRAM_CHANNELS` at any number, run the command again and read
`IGNORED MESSAGE | chat_id=...` when the channel posts.

Check that your models answer before starting:
```bash
docker compose run --rm app python -m app.agents.llm.check
```

## 3. Start everything
```bash
docker compose --profile telegram up -d
docker compose logs -f app telegram
```
Database migrations run when `app` starts. Everything restarts after a crash or reboot.

## 4. Open the dashboard
It listens on the server only. From your own computer:
```bash
ssh -L 8000:127.0.0.1:8000 you@your-server
```
Then open http://localhost:8000. Do not expose port 8000 to the internet.

## Updating
```bash
git pull && docker compose --profile telegram up -d --build
```

## Model reviews
The rules decide and enter without waiting for a model. The analysts, critic and orchestrator then
review each approved trade and can only block, shrink or exit it. With no model, or if it fails or
hits its daily limit, the rules alone decide.
`curl -H "Authorization: Bearer $API_AUTH_TOKEN" http://127.0.0.1:8000/api/agents/reviews`

## Channel results
`curl http://127.0.0.1:8000/api/research/sources` lists each channel's recorded 5 and 15 minute
returns. Treat a channel with fewer than 30 measured calls as unknown.
