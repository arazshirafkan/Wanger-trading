# Repository audit at the start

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
