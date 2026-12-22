# When something goes wrong

Commands are for the Docker setup in [DEPLOY.md](DEPLOY.md), run in the project folder. Once you
trade real money, add `--profile live` to every `docker compose` command.

## Stop everything now
1. Press **Stop** in the dashboard, or send `/stop` to the group bot. No more buys, and the signer
   refuses them too. Open trades are still watched and sold by their stop-losses.
2. To get out completely: **Trades** → sell everything, then **Money** → withdraw.
3. If the dashboard or the app cannot be trusted: `docker compose stop app`. Nothing can buy or
   sell while it is down, **including stop-losses**. Your coins stay in the trading wallet.

## Is it working?
```bash
docker compose ps
docker compose logs --since 1h app | grep -E "ERROR|CRITICAL"
```

| You see | It means | Do |
|---------|----------|----|
| `Staying in practice mode` | Real trading could not start; the line says why | Fix that, then `up -d` |
| `real positions are open but` | The app will not run while it cannot manage them | Start the signer: `up -d signer` |
| `BACKUP FAILED` in `logs backup` | No new backup | Check free disk space |
| A sell keeps failing | No route, or the pool is gone | It retries; check the coin on a chart |

## Backups
The `backup` service writes `./backups/miko_DATE.sql.gz` daily and keeps 14 days. Copy them off
the server now and then. They do **not** contain the trading wallet key: back that up as
[DEPLOY.md](DEPLOY.md) describes.

**Drill (do it once after setup, then monthly).** Loads the newest backup into a throwaway
database and counts what is in it. Your real data is not touched.
```bash
docker compose exec backup sh /scripts/restore_drill.sh
```

**Restore for real.** This replaces the current database.
```bash
docker compose stop app telegram
docker compose exec backup sh -c 'dropdb meco && createdb meco &&
  gzip -dc /backups/miko_DATE.sql.gz | psql -v ON_ERROR_STOP=1 --quiet meco'
docker compose --profile telegram up -d
```
If you trade real money, Miko then compares its records with the wallet when it starts.

## Kill-switch drill
With practice mode or a very small amount:
1. Press **Stop**. The top bar says Stopped.
2. Wait for a call or a few minutes: no new trade appears.
3. Close an open trade from **Trades**: it still sells.
4. Restart (`docker compose restart app`): it is still Stopped.
5. Press **Start**.

## The learned filter
The home screen says whether it is only watching or blocking buys. It can never make Miko buy
more. To throw it away and start again:
```bash
docker compose exec db psql -U postgres -d meco -c "delete from model_artifacts; delete from learning_samples"
docker compose restart app
```
To take the data elsewhere:
`docker compose exec app python -m app.learning.export > outcomes.jsonl`

## Lost or leaked
| What | Do |
|------|----|
| Setup code or `API_AUTH_TOKEN` leaked | Set a new one, restart, sign in again, re-enter AI key and bot token |
| An API key leaked | Revoke it at the provider, put the new one in `.env` |
| Signer passphrase leaked | Withdraw everything, then `docker compose down` and remove the signer volume to make a new wallet |
| Signer passphrase lost | The money in the trading wallet cannot be recovered |
| Phantom wallet compromised | The trading wallet only pays that address. Sell all, stop, and do not withdraw to it |
