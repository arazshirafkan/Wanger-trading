# Security audit

26 December 2026, on the state after version 0.1.0 was merged. **This audit was not independent**: it was made with the same
assistant that wrote the code, helped by outside scanners. It replaces no outside reviewer; the last section is written for one.

## What was done

| Method | Scope | Result |
|---|---|---|
| Reading the code | Sign-in, sessions, recovery, second factor, Google sign-in, sandbox, uploads, exports, headers, containers | Findings 1 to 4 |
| OWASP ZAP, active API scan, signed in | 108 paths of the container stack | 114 rules passed, none failed, 1 low warning (HTML for unknown addresses, intended). No answer with status 500 |
| Semgrep and Bandit | Python, TypeScript, Dockerfile, workflows | Two uses of `exec`, both the sandbox itself; finding 5 |
| Trivy | Container image | No secret and no fixable vulnerability; finding 6 |
| pip-audit, npm audit, gitleaks | Packages and the whole Git history, in CI | Nothing found |

The ZAP result has a limit: most of its 40,000 requests were refused as invalid input, and only 43 routes were reached beyond
that. It proves robust input checks more than it proves the logic behind them.

## Findings

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | A signed-in user could fill the memory of the worker: a strategy may write to standard output, and the parent collected all of it. 1.5 GB of output reached 2.9 GB of memory. No data was exposed | High | Fixed: the kernel limits the output to the size of a valid answer. `test_a_flood_of_output_cannot_fill_the_memory_of_the_worker` |
| 2 | The Twelve Data key travelled in the address of each request, where proxies and error texts record it | Medium | Fixed: sent in a header |
| 3 | With a borrowed session, 120 passwords a minute could be tried at *Change password* | Medium | Fixed: ten in five minutes |
| 4 | Behind the production overlay anybody could register | Medium for a private beta | Fixed: registration is closed there; `create-user` makes accounts |
| 5 | Dependency updates were proposed on the day of their release, when a hijacked package is most dangerous | Low | Fixed: seven days of waiting |
| 6 | Debian 12 in the image had 89 high or critical entries without a fix | Low, none reachable as far as known | Reduced by moving to Debian 13: no critical ones |

Accepted: ten wrong passwords lock an address out for five minutes, so a stranger can annoy an owner that way. See also the
[known limits](../SECURITY.md#known-limits).

## For an independent reviewer

Start with the [threat table](../SECURITY.md#what-is-protected-and-how) and `sh scripts/init-env.sh && docker compose up --build`.
Most valuable to attack, in this order:

1. The strategy sandbox: `backend/modules/backtesting/sandbox.py` and `sandbox_runner.py`. Can code leave the process, read the
   answers of others or stop the worker?
2. Access between users: every route with an identifier, background jobs, exports, and the shared caches.
3. Sign-in: the Google flow with a real client, linking of accounts, recovery with a second factor.
4. Money: concurrent paper orders, the append-only ledger, decision snapshots.
5. Prompt injection through names of portfolios and strategies into the text of a language model.
6. The public path: Caddy, the client address behind the proxy, rate limits with several processes.

Expected from the review: a written report, a severity for each finding, and a second look after the corrections.
