# Release readiness

Version 0.1.0, 25 December 2026.

**Ready** for personal use on one's own computer. **Not ready** for the public: see [open points](#open-points).

## Evidence

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL and Redis | 255 passed |
| Frontend unit tests | 16 passed |
| Browser tests on the built application | 12 passed, among them the full twelve-step path |
| Real market-data providers | 4 passed (Coinbase, Kraken, FRED, Frankfurter) |
| Formatting, lint, types | clean in both languages |
| Migrations | up, down and up again; models and database agree |
| Containers | stack built and healthy; read-only, no capabilities, unprivileged user |
| Backup | restored into a side database and into a new server; 63 comparisons equal; a damaged file was refused |
| Known vulnerabilities | none in Python or JavaScript packages |
| Secrets in the Git history | none |
| Accessibility | no WCAG 2.1 A or AA finding by axe on 18 pages in each language |

## Performance

Measured on one 4-core development machine with a journal of 5,000 trades, middle of five calls. Other work ran on the machine at times, so treat the
differences as approximate:

| Action | Before tuning | After |
|---|---|---|
| Import 5,000 trades from CSV | 22.8 s | 4.4 s |
| Performance lab | 0.90 s | 0.61 s |
| Overview | 0.91 s, 218 KB | 0.62 s, 20 KB |
| Learning centre | 1.6 s | 0.54 s |
| Journal page | 0.04 s | 0.05 s |

The first page load transfers about 150 KB of compressed script; the price chart adds 59 KB when it is opened. There has
been no test with many simultaneous users.

## Security review

A self-review of the code, not an independent one. Problems found and corrected during development:

| Found | Correction |
|---|---|
| `TRUNCATE` bypassed the append-only protection | A statement trigger, migration 0003 |
| Uploaded photos kept their location and camera data although the interface promised otherwise | Metadata and appended data are removed. 833 random images stayed pixel-identical; damaged files are refused |
| Several escape tests for the strategy sandbox passed without reaching the sandbox | Rewritten to attack the kernel filter directly |
| The imaging library first used for that had a published vulnerability without a fix | CI refused the build; the library was removed, not exempted |

Remaining limits are listed in [SECURITY.md](../SECURITY.md#known-limits).

## Open points

| Point | Needs |
|---|---|
| Google sign-in | A client id and secret from Google Cloud Console (free) |
| Shares and ETFs | A Twelve Data key (free) |
| Language model | An OpenAI-compatible endpoint, for example Ollama (free) |
| Self-service password reset | An email service |
| Public deployment | The owner's decision, a server and a domain |
| Data display to others | Permission under the terms of each source |
| Independent security review | A reviewer |
