"""Documentation checks for CI: required files, relative links, settings, routes and ADR references."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
REQUIRED = [
    "README.md",
    "ROADMAP.md",
    "ARCHITECTURE.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "CHANGELOG.md",
    "docs/PRD.md",
    "docs/API_CONTRACT.md",
    "docs/DATABASE_SCHEMA.md",
    "docs/TESTING.md",
    "docs/DEPLOYMENT.md",
    "docs/OPERATIONS.md",
    "docs/MARKET_DATA_SPEC.md",
    "docs/RISK_ENGINE_SPEC.md",
    "docs/AI_POLICY.md",
    "docs/CONFIGURATION.md",
    "docs/DATA_LICENSES.md",
    "docs/SECURITY_AUDIT.md",
    "docs/FINANCIAL_METHODOLOGY.md",
    "docs/PRIVACY.md",
    "docs/RISK_DISCLOSURE.md",
    ".env.example",
]


def slug(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def main() -> None:
    from backend.core.config import Settings
    from backend.models import Base

    problems = [f"missing {name}" for name in REQUIRED if not (ROOT / name).is_file()]
    skip = {"node_modules", ".venv", "test-results", "playwright-report"}
    docs = [p for p in ROOT.rglob("*.md") if not skip & set(p.parts)]
    known = {f"WANGER_{name.upper()}" for name in Settings.model_fields}
    known |= {
        "WANGER_HTTP_PORT",
        "WANGER_DOMAIN",
        "WANGER_TEST_DATABASE_URL",
        "WANGER_E2E_PORT",
        "WANGER_PYTHON",
    }
    paths = json.loads((ROOT / "packages/contracts/openapi.json").read_text())["paths"]
    routes = {re.sub(r"\{\w+\}", "{}", p) for p in paths}
    for path in [*docs, ROOT / ".env.example"]:
        text, name = path.read_text(encoding="utf-8"), path.relative_to(ROOT)
        for target in re.findall(r"\]\((?!https?:|mailto:)([^)\s]+)\)", text):
            file, _, anchor = target.partition("#")
            linked = (path.parent / file).resolve() if file else path
            if not linked.exists():
                problems.append(f"{name}: broken link {target}")
            elif anchor and anchor not in {
                slug(h) for h in re.findall(r"^#+ (.+)$", linked.read_text(encoding="utf-8"), re.M)
            }:
                problems.append(f"{name}: no heading for {target}")
        for var in set(re.findall(r"\bWANGER_[A-Z_]+[A-Z]\b", text)) - known:
            problems.append(f"{name}: unknown setting {var}")
        for route in re.findall(r"`(?:GET|POST|PATCH|PUT|DELETE) (/api/v1/[^`?\s]*)", text):
            if re.sub(r"\{\w+\}", "{}", route) not in routes:
                problems.append(f"{name}: unknown route {route}")
    listed = (ROOT / "docs/CONFIGURATION.md").read_text(encoding="utf-8")
    settings = {f"WANGER_{name.upper()}" for name in Settings.model_fields}
    problems += [f"docs/CONFIGURATION.md: {s} missing" for s in sorted(settings) if f"`{s}`" not in listed]
    schema = (ROOT / "docs/DATABASE_SCHEMA.md").read_text(encoding="utf-8") if not problems else ""
    if schema:
        problems += [
            f"docs/DATABASE_SCHEMA.md: table {t} missing"
            for t in Base.metadata.tables
            if f"`{t}`" not in schema
        ]
    adrs = {p.name[:4] for p in (ROOT / "docs/adr").glob("0*.md")}
    for source in [*ROOT.glob("backend/**/*.py"), *docs]:
        for number in re.findall(r"ADR-(\d{4})", source.read_text(encoding="utf-8")):
            if number not in adrs:
                problems.append(f"{source.relative_to(ROOT)}: ADR-{number} does not exist")
    print(*problems or [f"{len(docs)} documents checked"], sep="\n")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
