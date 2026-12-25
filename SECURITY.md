# Security

## Reporting a problem

Use **Security → Report a vulnerability** on the GitHub repository. Please do not open a public issue and do not test
against other people's data. The owner must switch on *Private vulnerability reporting* in the repository settings for
that button to appear.

## What is protected, and how

| Threat | Protection | Tested in |
|---|---|---|
| Reading another user's data | Every query filters by owner; foreign ids give 404 | `test_no_resource_is_reachable_by_another_user` |
| Missing sign-in check | Every route is tried without a session | `test_every_route_needs_a_session` |
| Stolen password table | Argon2id | `test_cookie_flags_and_storage` |
| Stolen session table | Only a hash of each session token is stored | same |
| Session theft in the browser | `HttpOnly`, `SameSite=Lax`, `Secure` in production; revoked on password change | `test_logout_and_password_change_revoke` |
| Forged requests | A CSRF token bound to the session on every write | `test_csrf_is_required_and_bound_to_the_session` |
| Password guessing | Limits per address and per account; the same answer for unknown accounts | `test_rate_limit`, `test_login_does_not_reveal_accounts` |
| Script injection | React escaping, no raw HTML, a content security policy that allows only own scripts | API and browser tests |
| SQL injection | Bound parameters only | `test_sql_injection_is_data` |
| Malicious uploads | Only real images, with everything but the picture removed; generated names; size limits | `test_only_real_images`, `test_path_traversal_and_size` |
| Hostile strategy code | [Sandbox](docs/adr/0005-strategy-sandbox.md) | `test_escapes_never_succeed`, `test_kernel_filter_holds_when_the_screen_is_bypassed` |
| Account takeover through Google | PKCE, `state`, `nonce`, no linking by matching email | mocked provider tests |
| Private data to an AI provider | Consent per user; nothing is sent without it | mocked provider tests |
| Insecure production settings | The application refuses to start | unit test and CI |
| Secrets in Git | The whole history is scanned in CI | `repository` job |

Containers run as an unprivileged user with a read-only file system, no capabilities and no privilege escalation.

## Known limits

- **Encryption at rest is the operator's job.** Encrypt the disk and the backups; the database holds plain data.
- **There is no email service**, so addresses are not verified and there is no self-service password reset. An operator
  resets a password with `python -m backend.cli reset-password`.
- **There is no second factor** for password accounts.
- **`style-src` allows inline styles**, which the chart library needs. Scripts are not affected.
- **Rate limits count per process** when Redis is absent.
- **The code has had no independent security review.** Arrange one before inviting the public.

The latest self-review is in [docs/RELEASE_READINESS.md](docs/RELEASE_READINESS.md#security-review).
