"""Economic background from FRED: published figures only, each with its date and unit."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import String

from backend.adapters.base import ProviderError
from backend.adapters.registry import providers
from backend.core.clock import utcnow
from backend.core.db import Base, Money, session_factory
from backend.modules.market_data.service import call_provider

# id, unit, how the change is measured, months between observations (0 = daily)
SERIES: tuple[tuple[str, str, str, int], ...] = (
    ("DFF", "percent", "difference", 0),
    ("DGS10", "percent", "difference", 0),
    ("T10Y2Y", "percent", "difference", 0),
    ("CPIAUCSL", "index", "yearly_percent", 1),
    ("UNRATE", "percent", "difference", 1),
    ("VIXCLS", "points", "difference", 0),
    ("DTWEXBGS", "index", "percent", 0),
)
REFRESH = timedelta(hours=6)
HISTORY = timedelta(days=800)


class MacroObservation(Base):
    __tablename__ = "macro_observations"
    series: Mapped[str] = mapped_column(String(20), primary_key=True)
    day: Mapped[datetime] = mapped_column(primary_key=True)
    value: Mapped[Money]
    fetched_at: Mapped[datetime]


def _refresh(db: Session, series: str) -> str | None:
    """Fetch when the last attempt is old. Returns an error, or None."""
    now = utcnow()
    newest, fetched = db.execute(
        select(func.max(MacroObservation.day), func.max(MacroObservation.fetched_at)).where(MacroObservation.series == series)
    ).one()  # fmt: skip
    if fetched is not None and now - fetched < REFRESH:
        return None
    provider = providers().get("fred")
    read = getattr(provider, "observations", None)
    if read is None:
        return "provider_not_configured"
    since = (newest - timedelta(days=60) if newest else now - HISTORY).date()
    try:
        rows: list[tuple[date, Decimal]] = call_provider(db, "fred", lambda: read(series, since))
    except ProviderError as exc:
        return str(exc)
    if not rows:
        return "no observations"
    values = [
        {"series": series, "day": datetime.combine(d, time(), UTC), "value": v, "fetched_at": now}
        for d, v in rows
    ]
    with session_factory().begin() as own:
        statement = insert(MacroObservation).values(values)
        own.execute(  # published figures are revised, so a newer value replaces an older one
            statement.on_conflict_do_update(
                index_elements=["series", "day"],
                set_={"value": statement.excluded.value, "fetched_at": statement.excluded.fetched_at},
            )
        )
    return None


def _change(rows: list[MacroObservation], how: str) -> tuple[Decimal | None, datetime | None]:
    """(change, compared with)"""
    last = rows[-1]
    if how == "yearly_percent":
        before = next(
            (r for r in rows if (r.day.year, r.day.month) == (last.day.year - 1, last.day.month)), None
        )
        return (last.value / before.value - 1, before.day) if before and before.value else (None, None)
    if len(rows) < 2:
        return None, None
    before = rows[-2]
    if how == "percent":
        return (last.value / before.value - 1, before.day) if before.value else (None, None)
    return last.value - before.value, before.day


def snapshot(db: Session, points: int = 60) -> list[dict[str, Any]]:
    out = []
    for series, unit, how, months in SERIES:
        error = _refresh(db, series)
        rows = list(
            db.scalars(
                select(MacroObservation)
                .where(MacroObservation.series == series)
                .order_by(MacroObservation.day)
                .execution_options(populate_existing=True)
            )
        )
        item: dict[str, Any] = {
            "series": series, "unit": unit, "change_kind": how, "monthly": months > 0, "source": "fred", "error": error,
            "url": f"https://fred.stlouisfed.org/series/{series}",
        }  # fmt: skip
        if rows:
            change, compared = _change(rows, how)
            allowed = timedelta(days=80 if months else 12)
            item |= {
                "value": rows[-1].value, "day": rows[-1].day, "change": change, "compared_with": compared,
                "fetched_at": rows[-1].fetched_at, "stale": utcnow() - rows[-1].day > allowed,
                "history": [[r.day, r.value] for r in rows[-points:]],
            }  # fmt: skip
        else:
            item |= {
                "value": None,
                "day": None,
                "change": None,
                "compared_with": None,
                "fetched_at": None,
                "stale": True,
                "history": [],
            }
        out.append(item)
    return out
