# Deployment

Nothing in this repository deploys by itself, and no public installation exists.

## On one computer

`sh scripts/init-env.sh && docker compose up --build -d`, then open <http://localhost:8000>. All ports listen on
`127.0.0.1` only.

## On a public server

You need a Linux server with Docker, a domain name that points to it, and ports 80 and 443 open.

1. Read [Before inviting other people](#before-inviting-other-people).
2. Clone the repository and run `sh scripts/init-env.sh`.
3. Add `WANGER_DOMAIN=trading.example.com` to `.env` with your own domain.
4. Start it:
   ```sh
   docker compose -f docker-compose.yml -f infrastructure/compose.production.yml up --build -d
   ```
5. Check `https://<your domain>/ready`: `database` and `worker` must be `ok`.
6. Create your account; registration is closed behind this overlay unless you set `WANGER_REGISTRATION_ENABLED=true`:
   ```sh
   docker compose exec api python -m backend.cli create-user you@example.com "Your name"
   ```
7. Set up daily [backups](OPERATIONS.md#backup) and an outside check of `/ready`.

The overlay adds Caddy, which obtains and renews the HTTPS certificate for free. In production mode the application
refuses to start with the development secret, without secure cookies, or with plain `http` addresses.

The overlay was run on a development machine with the domain `localhost`: HTTPS, the redirect, secure cookies and rate
limits behind the proxy worked. **It has not been run on a public server yet**, so obtaining a public certificate is
untested.

## Google sign-in (free)

1. In Google Cloud Console create a project, configure the OAuth consent screen, then create an *OAuth client ID* of type
   *Web application*.
2. Register `<WANGER_PUBLIC_URL>/api/v1/auth/oidc/google/callback` as the redirect URI.
3. Put the client id and secret in `WANGER_GOOGLE_CLIENT_ID` and `WANGER_GOOGLE_CLIENT_SECRET` in `.env`, never in Git.

4. Prove it: `docker compose exec api python -m backend.cli check-services` asks Google whether the id and secret are right.
   Then sign in once with a browser, which alone proves the whole path.

## US shares (optional)

Create a free key at [Twelve Data](https://twelvedata.com), set `WANGER_TWELVE_DATA_API_KEY`, and run `check-services` as above.

## Email (optional)

Any SMTP server works. Set the `WANGER_SMTP_*` values from [.env.example](../.env.example); production requires an
encrypted connection. New accounts then receive a link to confirm their address, and *Forgot your password?* appears on
the sign-in page. `python -m backend.cli check-services --email-to you@example.com` sends a test message. Messages are sent by the worker and retried. Make sure `WANGER_PUBLIC_URL` is right: the links use it.

## More people

Plan for about 50 people at once per API process; on four fast cores 100 were comfortable, on slower ones not. Set
`WEB_CONCURRENCY=2` in `.env` for a second process, which helped 200 people ([figures](RELEASE_READINESS.md#performance)). Each
process may open 42 database connections and PostgreSQL allows 100, so raise `max_connections` before using three.

## Free hosting

Any always-on computer works. Free tiers that put services to sleep are not suitable: the worker must run constantly to
evaluate paper orders. Check a provider's current terms before relying on one.

## Update

```sh
docker compose run --rm ops backup
git pull && docker compose up --build -d
```

Migrations run first; the application starts only if they succeed.

**Rollback.** If a release had no new migration, check out the previous revision and start it again. Otherwise restore the
backup you made before the update into an empty database. Do not run `alembic downgrade` on real data: it drops the newer
tables with their contents.

## Before inviting other people

- Get permission for the market data, or switch the sources off: [DATA_LICENSES](DATA_LICENSES.md).
- Encrypt the disk and the backups.
- Publish a privacy notice and terms of use that fit your country, starting from [PRIVACY](PRIVACY.md) and the
  [risk disclosure](RISK_DISCLOSURE.md), and check whether local rules on financial services
  apply.
- Offer your users the source code, as the [licence](../LICENSE) requires when you change it.
- Arrange an independent security review.
