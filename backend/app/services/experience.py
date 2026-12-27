"""Accurate experience calculation from employment dates."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _parse(d: Any) -> Optional[date]:
    if d in (None, "", "present", "Present", "current"):
        return None
    if isinstance(d, date):
        return d
    for fmt in ("%Y-%m-%d", "%Y-%m", "%m/%Y", "%b %Y", "%B %Y"):
        try:
            return datetime.strptime(str(d).strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date: {d!r}")


def _merge(intervals: List[Tuple[date, date]]) -> List[Tuple[date, date]]:
    merged: List[Tuple[date, date]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def total_experience_years(history: Iterable[Dict[str, Any]], today: Optional[date] = None) -> float:
    """Sum of non-overlapping employment periods, in years (1 decimal). Internships flagged `exclude` are skipped."""
    today = today or date.today()
    intervals = []
    for item in history or []:
        if item.get("exclude"):
            continue
        start = _parse(item.get("start"))
        if not start:
            continue
        end = _parse(item.get("end")) or today
        if end > today:
            end = today
        if end > start:
            intervals.append((start, end))
    days = sum((e - s).days for s, e in _merge(intervals))
    return round(days / 365.25, 1)


def describe_experience(years: float) -> str:
    y = int(years)
    m = int(round((years - y) * 12))
    if m == 12:
        y, m = y + 1, 0
    parts = []
    if y:
        parts.append(f"{y} year{'s' if y != 1 else ''}")
    if m:
        parts.append(f"{m} month{'s' if m != 1 else ''}")
    return " ".join(parts) or "less than a month"
