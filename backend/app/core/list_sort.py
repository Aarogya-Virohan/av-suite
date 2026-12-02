"""Allowlisted sorting for list endpoints (N1).

A list names its sortable fields once, in a `SortSpec`. The client sends a
short key (`?sort=amount&order=desc`), never a column name; an unknown key or
direction is a 422 that lists the allowed keys. Every order ends in the row id
(same direction), so OFFSET pages never repeat or skip a row.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Mapping, Sequence

from fastapi import HTTPException
from sqlalchemy import nulls_last

from app.core.timezone import CLINIC_TZ

DIRECTIONS = ("asc", "desc")


@dataclass(frozen=True)
class SortKey:
    """One sortable field: its column(s), default direction and whether NULLs exist."""

    columns: Sequence[Any]
    default_dir: str = "asc"
    nullable: bool = False
    # Name of a join the query must add when this key is used (the repository decides how).
    needs: str | None = None


@dataclass(frozen=True)
class SortSpec:
    keys: Mapping[str, SortKey]
    default: str
    tie_break: Any
    allowed: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "allowed", tuple(self.keys))

    def resolve(self, sort: str | None, order: str | None) -> tuple[str, str]:
        """Validated (key, direction). None means the list's default."""

        key = sort or self.default
        if key not in self.keys:
            raise HTTPException(
                status_code=422,
                detail=f"Cannot sort by '{sort}'. Allowed: {', '.join(self.allowed)}.",
            )
        if order is not None and order not in DIRECTIONS:
            raise HTTPException(status_code=422, detail="order must be 'asc' or 'desc'.")
        return key, order or self.keys[key].default_dir

    def needs(self, sort: str | None) -> str | None:
        """The join the chosen key requires, if any."""

        return self.keys[sort or self.default].needs

    def order_by(self, sort: str | None, order: str | None) -> list[Any]:
        key, direction = self.resolve(sort, order)
        spec = self.keys[key]
        clauses: list[Any] = []
        for column in spec.columns:
            clause = column.asc() if direction == "asc" else column.desc()
            clauses.append(nulls_last(clause) if spec.nullable else clause)
        clauses.append(self.tie_break.asc() if direction == "asc" else self.tie_break.desc())
        return clauses


def india_day_start(day: date) -> datetime:
    """00:00 India time of `day`, as UTC."""

    return datetime.combine(day, time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)


def india_day_end(day: date) -> datetime:
    """Start of the day after `day` in India time, as UTC (use with `<`)."""

    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)


def check_range(start: date | None, end: date | None) -> None:
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date.")
