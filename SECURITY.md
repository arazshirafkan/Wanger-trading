# Security

## Reporting a problem

Use **Security → Report a vulnerability** on the GitHub repository. Please do not open a public issue and do not test
against other people's data. The owner must switch on *Private vulnerability reporting* in the repository settings for
that button to appear.

## What is protected, and how

| Threat | Protection | Tested in |
|---|---|---|
| Reading another user's data | Every query filters by owner; foreign ids give 404. The test fails when a new route with an id is not tried by a second user | `test_no_resource_is_reachable_by_another_user` |
| Missing sign-in check | Every route is tried without a session | `test_every_route_needs_a_session` |
| Stolen password table | Argon2id | `test_cookie_flags_and_storage` |
| Stolen session table | Only a hash of each session token is stored | same |
| Session theft in the browser | `HttpOnly`, `SameSite=Lax`, `Secure` in production; revoked on password change; ends after 3 unused days ([ADR-0012](docs/adr/0012-server-sessions.md)) | `test_logout_and_password_change_revoke`, `test_unused_sessions_end` |
| Forged requests | A CSRF token bound to the session on every write | `test_csrf_is_required_and_bound_to_the_session` |
| Password guessing | Limits per address and per account; the same answer for unknown accounts. At most four password hashes are computed at once, so a flood cannot fill the memory | `test_rate_limit`, `test_login_does_not_reveal_accounts` |
| Stolen password | Optional second factor: RFC 6238 codes that work once, ten single-use recovery codes; the secret is encrypted | `test_second_factor` |
| Stolen or guessed email link | One-time, hashed, valid for one hour (reset) or one day (address); the secret stays behind `#`, out of logs; a reset does not switch the second factor off | `test_password_reset`, `test_expired_link` |
| Script injection | React escaping, no raw HTML, a content security policy that allows only own scripts | API and browser tests |
| SQL injection | Bound parameters only | `test_sql_injection_is_data` |
| Malicious uploads | Only real images, with everything but the picture removed; generated names; size limits | `test_only_real_images`, `test_path_traversal_and_size` |
| Hostile strategy code | [Sandbox](docs/adr/0005-strategy-sandbox.md) | `test_escapes_never_succeed`, `test_kernel_filter_holds_when_the_screen_is_bypassed`, `test_a_flood_of_output_cannot_fill_the_memory_of_the_worker` |
| Account takeover through Google | PKCE, `state`, `nonce`, no linking by matching email | mocked provider tests |
| Private data to an AI provider | Consent per user; nothing is sent without it | mocked provider tests |
| Reading the service figures | `/metrics` does not exist without its token and holds no ids or user data | `test_metrics_need_their_token_and_hold_no_identifiers` |
| Insecure production settings | The application refuses to start | unit test and CI |
| Secrets in Git | The whole history is scanned in CI | `repository` job |

Containers run as an unprivileged user with a read-only file system, no capabilities and no privilege escalation.

## Known limits

- **Encryption at rest is the operator's job.** Encrypt the disk and the backups; the database holds plain data.
- **Email needs an SMTP server** that the operator configures. Without one, addresses are not verified and only an
  operator can reset a password, with `python -m backend.cli reset-password`.
- **Registration tells whether an address is taken.** Hiding that needs email confirmation before the first sign-in, which an
  installation without SMTP cannot offer. Attempts are limited to ten an hour per address of origin.
- **An unconfirmed address does not limit an account.** Confirming shows that a reset link will reach the owner.
- **The second factor covers password sign-in.** Google sign-in relies on Google's own.
- **`style-src` allows inline styles**, which the chart library needs. Scripts are not affected.
- **Rate limits count per process** when Redis is absent.
- **The code has had no independent security review.** Arrange one before inviting the public.

The latest audit, not an independent one, is [docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md).
