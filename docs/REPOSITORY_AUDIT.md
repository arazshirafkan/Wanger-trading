# Repository audits

## At the start

25 December 2026, revision `a339614`.

| Question | Finding |
|---|---|
| Contents | One file, `README.md`, with a title. No code, configuration, dependencies or tests |
| Branches | `main` with one commit |
| Visibility | Public |
| Secrets in history | None found |
| Continuous integration | None |
| Licence | None |

**Consequences.** Nothing had to be kept compatible, so the structure in [ARCHITECTURE](../ARCHITECTURE.md) was chosen
freely. Because the repository is public, secret scanning covers the whole history from the first build, and test data is
synthetic. The title in `README.md` was replaced by the present document; no other existing file was changed.

## Before the upgrade

26 December 2026, revision `0027f58`, against the wider product requirements. "Critical" would have meant wrong money, leaked
data or an open door; none was found.

| Finding | Severity | Result |
|---|---|---|
| No technical indicators, no analysis of an instrument | high | Built, checked against TA-Lib |
| One plain chart without tools, layouts or live movement | high | Built |
| No watchlists, scanner or alerts | high | Built |
| No VaR, CVaR, risk contribution, margin or weekly loss limit | high | Built |
| Backtests on one timeframe, without monthly returns, optimisation table or comparison | medium | Built |
| Paper trading without stop-limit orders or equity curve | medium | Built |
| Prices only polled; no replacement when Coinbase fails | medium | Streaming, and a labelled replacement for display |
| Researcher with six workflows and no evaluation set | medium | Ten workflows, 60 judged answers in two languages |
| No public first page; both languages downloaded by everybody | medium | Built; first load fell from 176 to 97 KB |
| New routes could miss the cross-user test unnoticed | medium | The test now fails for an untried route |
| No figures for a monitor | medium | `/metrics` |
| Sessions lived 14 days even when unused | low | End after 3 unused days |
| Load test without the slowest 1 %, processor or memory | low | Added; it exposed two bottlenecks, both corrected |
| Google, Twelve Data and SMTP unproven with real accounts | external | Still open: needs the owner's credentials |

The architecture met the new requirements, so it was extended and not rewritten.
