# Run Miko on a VPS

Miko starts in practice mode: no wallet and no real money. Stay there until its results justify
more; see [Trading real money](#trading-real-money).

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
Then open http://localhost:8000 in a browser with the Phantom extension. Do not expose port 8000
to the internet.

The first time, Miko asks for the setup code (your `API_AUTH_TOKEN`) and makes that wallet the
owner. It then walks you through your limits, AI key and Telegram group.

- **Group bot:** create it in @BotFather and paste its token in the app. It reads calls, reports
  trades, and takes `/status` and `/stop`. It cannot see other bots' messages; for bot-posted
  channels use the reader in step 2, which is optional if the group bot covers your calls.
- **Changed `API_AUTH_TOKEN`?** Everyone is signed out, and the AI key and bot token must be
  entered again.
- **Lost the owner wallet?** `docker compose exec db psql -U postgres -d meco -c
  "delete from operator_state where key='owner'"`, then sign in again with the setup code.

## Updating
```bash
git pull && docker compose --profile telegram up -d --build
```
When trading real money, add `--profile live`.

## Trading real money
Meme coins can lose everything you put in, and nothing here has been shown to make a profit. Run
practice mode first and read the results. Start with an amount you can afford to lose.

Miko trades from its own wallet. A separate signer program holds that wallet's key, checks every
swap before signing it, enforces its own SOL limits and only ever withdraws to your address.

1. Sign in to the dashboard once (step 4), so Miko knows who the owner is.
2. Create the signer's secrets, on the server only:
   ```bash
   cp signer.env.example signer.env && chmod 600 signer.env
   openssl rand -hex 32   # SIGNER_PASSPHRASE; keep a copy somewhere safe, away from the server
   ```
3. Add to `.env`, leaving live trading off for now:
   ```
   SIGNER_SOCKET=/run/signer/miko.sock
   LIVE_TRADING=false
   ```
4. `docker compose --profile telegram --profile live up -d --build`
5. In the dashboard open **Money**: create the trading wallet, add a little SOL from Phantom and
   set the hard limits. Try a small withdrawal to see it come back.
6. Set `LIVE_TRADING=true` in `.env` and run the command from step 4 again. The badge at the top
   must say **REAL MONEY**. If it says PRACTICE, `docker compose logs app signer` says why.

**Real money has to be earned.** Miko stays in practice until it has 200 finished practice trades
over at least 7 days, a profit on the average trade after fees, and never fell more than 20% from
its peak. The log says what is still missing. To go ahead anyway, knowing past data showed a loss,
for example for one tiny round trip, set `LIVE_WITHOUT_PRACTICE_RECORD=true`. The signer's limits
still apply.

**Back up the wallet.** The key is stored encrypted on the server. Copy it somewhere else; with the
passphrase it is the only way to recover the money if the server dies.
```bash
docker compose cp signer:/data/wallet.key ./wallet.key.backup
```

**Going back to practice:** sell everything first (stop buying, then close each trade), withdraw,
then set `LIVE_TRADING=false`. With it off, nothing watches positions bought with real money.

**Always pass `--profile live`** to `docker compose` once you are live, updates included. If the app
finds real positions open and no signer, it stops and retries rather than leave them unwatched.

## Backups and problems
The database is backed up daily to `./backups`. [RUNBOOK.md](RUNBOOK.md) covers restoring,
stopping everything and the two drills to run after setup.

## Model reviews
The rules decide and enter without waiting for a model. The analysts, critic and orchestrator then
review each approved trade and can only block, shrink or exit it. With no model, or if it fails or
hits its daily limit, the rules alone decide.
`curl -H "Authorization: Bearer $API_AUTH_TOKEN" http://127.0.0.1:8000/api/agents/reviews`

## Channel results
`curl -H "Authorization: Bearer $API_AUTH_TOKEN" http://127.0.0.1:8000/api/research/sources` lists each channel's recorded 5 and 15 minute
returns. Treat a channel with fewer than 30 measured calls as unknown.
