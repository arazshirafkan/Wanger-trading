# Operations

## Health

| Address | Use |
|---|---|
| `/health` | The process runs. For restarts |
| `/ready` | 200 when the database answers; also reports Redis and the worker. For monitoring |

Settings → System shows the state of each data source to signed-in users.

`/metrics` gives request counts, durations, database connections, job counts and the worker's age in the Prometheus format.
It answers 404 until `WANGER_METRICS_TOKEN` is set; the monitor sends it as `Authorization: Bearer …`. Request figures count
per API process. Useful alarms: `wanger_worker_heartbeat_age_seconds` above 120, `wanger_jobs{status="failed"}` rising, and
responses with status 500 or 503.

Unhandled errors go to the log under `wanger.errors`. To send them to a tracker such as GlitchTip, replace `error_tracker` in
`backend/core/logging.py`.

Logs are JSON, one line per event, with a request id that users also see in error messages: `docker compose logs api worker`.
Passwords, tokens and request bodies are not logged.

## Backup

```sh
docker compose run --rm ops backup                 # prints the prefix, for example /backups/20261225T210633Z
docker compose run --rm ops verify /backups/<time>
```

A backup is a consistent dump, the uploaded images, row counts and checksums. `verify` restores it into a temporary
database and compares every table's row count, the sum of all ledgers, the hashes of all decisions and the number of
protective triggers.

Run it daily, for example with this line in `crontab -e`:

```
15 3 * * * cd /srv/wanger && p=$(docker compose run --rm -T ops backup | tail -1) && docker compose run --rm -T ops verify "$p"
```

Cron mails you the output when it fails. Then copy the files off the machine and **encrypt them**: they contain personal data in plain form.
Nothing deletes old backups for you.

## Restore

`restore` works only on an empty database and an empty upload directory, so it cannot overwrite data.

```sh
docker compose stop api worker
docker compose exec postgres createdb -U wanger wanger_restored
docker compose run --rm -e DATABASE_URL="postgresql://wanger:$POSTGRES_PASSWORD@postgres:5432/wanger_restored" \
  -e UPLOAD_DIR=/tmp/uploads ops restore /backups/<time>
```

This checks a restore beside the running database. To recover a lost server, start with new volumes, run only
`docker compose up -d postgres`, then `docker compose run --rm ops restore /backups/<time>` and `docker compose up -d`.

## Accounts

```sh
docker compose exec api python -m backend.cli reset-password person@example.com   # also ends all sessions
docker compose exec api python -m backend.cli disable-2fa person@example.com      # lost phone and recovery codes
docker compose exec api python -m backend.cli set-plan person@example.com professional
docker compose exec api python -m backend.cli sync-specs                          # refresh tick sizes and minimums
```

Confirm who is asking before you reset a password or switch off a second factor.

## When something is wrong

| Sign | Likely cause | What to do |
|---|---|---|
| `worker` is `down` in `/ready` | The worker stopped | `docker compose restart worker`; unfinished jobs return to the queue |
| Paper orders do not fill | Stale quote, closed market, or the worker | Look at the label beside the price, then `/ready` |
| "The price source is not answering" | The provider or your network | Settings → System; it retries by itself |
| Backtest failed | The error is shown on the run | Correct the strategy or shorten the range |
| "Python strategies are disabled" | Not Linux, or switched off | Use rules, or run on Linux |
| Reconciliation shows a difference | A serious bug | Stop the worker, make a backup, report it |
| Emails do not arrive | Wrong SMTP settings, or the provider refuses the sender | Settings → System shows failed jobs; the reason is in the worker's log |
| Disk is full | Images or old backups | Move backups away; plans limit images per user |
| 429 for everyone behind a proxy | All requests share the proxy's address | Set `WANGER_TRUSTED_PROXY_HOPS` to the number of proxies |

## If data may have leaked

1. Take the server off the network; keep the disk.
2. Change `WANGER_SECRET_KEY` and the database password, and end all sessions with
   `docker compose exec postgres psql -U wanger -c 'DELETE FROM sessions'`.
   The new key also makes authenticator codes unreadable: people sign in with a recovery code and set it up again.
3. Replace the Google, Twelve Data, SMTP and AI keys.
4. Read `audit_logs` and the container logs, tell the people affected, and follow your legal duties.
