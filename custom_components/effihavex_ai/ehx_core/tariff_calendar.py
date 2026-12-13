"""Local civil-time tariff selection with UTC boundaries."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from itertools import combinations
import re
from typing import Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .tariff_rates import PriceSource
from .temporal import as_utc

MAX_TARIFF_CALENDAR_RULES = 24

_RULE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_TIME_ZONE = re.compile(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*")
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DAY = timedelta(days=1)
_SECOND = timedelta(seconds=1)
_WEEKLY_OCCURRENCES = 3


def _minutes(clock: object, *, end: bool = False) -> int:
    if end and clock == "24:00":
        return 24 * 60
    if not isinstance(clock, str) or _CLOCK.fullmatch(clock) is None:
        raise ValueError("time must use HH:MM; 24:00 is valid only for the end")
    return int(clock[:2]) * 60 + int(clock[3:])


def _date(value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        raise ValueError("effective dates must use YYYY-MM-DD")
    return date.fromisoformat(value)


@dataclass(frozen=True, slots=True)
class TariffCalendarRule:
    """A weekly local clock window within a half-open range of local dates."""

    id: str
    name: str
    weekdays: tuple[int, ...]
    start: str
    end: str
    effective_from: date | None = None
    effective_until: date | None = None
    import_price: PriceSource | None = None
    export_price: PriceSource | None = None
    _start_minute: int = field(init=False, repr=False)
    _end_minute: int = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or _RULE_ID.fullmatch(self.id) is None:
            raise ValueError("invalid tariff calendar rule ID")
        if not isinstance(self.name, str) or len(self.name) > 64 or not self.name.isprintable():
            raise ValueError("a tariff calendar rule name must contain 1 to 64 printable characters")
        name = self.name.strip()
        if not name:
            raise ValueError("a tariff calendar rule name is required")
        object.__setattr__(self, "name", name)
        if (not isinstance(self.weekdays, (list, tuple)) or not 1 <= len(self.weekdays) <= 7
                or any(type(day) is not int or not 0 <= day <= 6 for day in self.weekdays)
                or len(set(self.weekdays)) != len(self.weekdays)):
            raise ValueError("weekdays must be distinct integers from 0 to 6")
        object.__setattr__(self, "weekdays", tuple(sorted(self.weekdays)))
        start, end = _minutes(self.start), _minutes(self.end, end=True)
        if start >= end:
            raise ValueError("start must precede end; split overnight windows at midnight")
        object.__setattr__(self, "_start_minute", start)
        object.__setattr__(self, "_end_minute", end)

        for day in (self.effective_from, self.effective_until):
            if day is not None and (type(day) is not date or not 2 <= day.year <= 9998):
                raise ValueError("effective dates must be between years 2 and 9998")
        if self.effective_from is not None and self.effective_until is not None:
            if self.effective_from >= self.effective_until:
                raise ValueError("effective_from must precede the exclusive effective_until date")
        if any(price is not None and not isinstance(price, PriceSource)
               for price in (self.import_price, self.export_price)):
            raise ValueError("calendar price overrides must be price sources or null")
        if self.import_price is None and self.export_price is None:
            raise ValueError("a tariff calendar rule requires at least one price override")

    @classmethod
    def from_dict(cls, data: object) -> Self:
        required = {"id", "name", "weekdays", "start", "end"}
        optional = {"effective_from", "effective_until", "import_price", "export_price"}
        if not isinstance(data, Mapping) or not required <= data.keys() or data.keys() - (required | optional):
            raise ValueError("invalid tariff calendar rule fields")
        inbound, outbound = data.get("import_price"), data.get("export_price")
        return cls(
            id=data["id"], name=data["name"], weekdays=data["weekdays"], start=data["start"], end=data["end"],
            effective_from=_date(data.get("effective_from")), effective_until=_date(data.get("effective_until")),
            import_price=PriceSource.from_dict(inbound) if inbound is not None else None,
            export_price=PriceSource.from_dict(outbound) if outbound is not None else None,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id, "name": self.name, "weekdays": list(self.weekdays), "start": self.start, "end": self.end,
            "effective_from": self.effective_from.isoformat() if self.effective_from is not None else None,
            "effective_until": self.effective_until.isoformat() if self.effective_until is not None else None,
            "import_price": self.import_price.as_dict() if self.import_price is not None else None,
            "export_price": self.export_price.as_dict() if self.export_price is not None else None,
        }

    def matches(self, local: datetime) -> bool:
        day = local.date()
        minute = local.hour * 60 + local.minute
        return (
            (self.effective_from is None or day >= self.effective_from)
            and (self.effective_until is None or day < self.effective_until)
            and day.weekday() in self.weekdays
            and self._start_minute <= minute < self._end_minute
        )

    def overlaps(self, other: TariffCalendarRule) -> bool:
        if self._end_minute <= other._start_minute or other._end_minute <= self._start_minute:
            return False
        start = max(self.effective_from or date.min, other.effective_from or date.min)
        end = min(self.effective_until or date.max, other.effective_until or date.max)
        days = (end - start).days
        shared_weekdays = set(self.weekdays).intersection(other.weekdays)
        return any((weekday - start.weekday()) % 7 < days for weekday in shared_weekdays)

    def clocks_near(self, today: date) -> set[datetime]:
        # A backwards transition can revisit the previous local date. Look past
        # a skipped occurrence as well as an occurrence already elapsed today.
        first = max(today - _DAY, self.effective_from or date.min)
        clocks = {datetime.combine(day, time.min)
                  for day in (self.effective_from, self.effective_until) if day is not None}
        for weekday in self.weekdays:
            step = (weekday - first.weekday()) % 7
            for occurrence in range(_WEEKLY_OCCURRENCES):
                day = first + timedelta(days=step + occurrence * 7)
                if self.effective_until is not None and day >= self.effective_until:
                    break
                midnight = datetime.combine(day, time.min)
                clocks.add(midnight + timedelta(minutes=self._start_minute))
                clocks.add(midnight + timedelta(minutes=self._end_minute))
        return clocks


@dataclass(frozen=True, slots=True)
class CalendarSelection:
    rule: TariffCalendarRule | None
    next_boundary: datetime | None


def _utc_boundaries(clock: datetime, zone: ZoneInfo) -> set[datetime]:
    """Map real clock labels and include the jump across a repeated or missing label."""
    first = clock.replace(tzinfo=zone, fold=0).astimezone(UTC)
    second = clock.replace(tzinfo=zone, fold=1).astimezone(UTC)
    if first == second:
        return {first}

    before, after = sorted((first, second))
    candidates = {stamp for stamp in (before, after) if stamp.astimezone(zone).replace(tzinfo=None) == clock}
    offset = before.astimezone(zone).utcoffset()
    if after.astimezone(zone).utcoffset() != offset:
        # ZoneInfo transitions have whole-second timestamps. These two fold
        # projections bracket the transition, even for nonexistent clocks.
        while after - before > _SECOND:
            middle = before + _SECOND * ((after - before) // _SECOND // 2)
            if middle.astimezone(zone).utcoffset() == offset:
                before = middle
            else:
                after = middle
        candidates.add(after)
    return candidates


@dataclass(frozen=True, slots=True)
class TariffCalendar:
    """Bounded, nonoverlapping tariff rules in a loaded IANA time zone."""

    time_zone: str
    rules: tuple[TariffCalendarRule, ...] = ()
    _zone: ZoneInfo = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if (not isinstance(self.time_zone, str) or len(self.time_zone) > 96
                or _TIME_ZONE.fullmatch(self.time_zone) is None
                or self.time_zone.split("/")[0] in {"localtime", "posix", "right"}):
            raise ValueError("calendar requires an IANA time zone")
        try:
            zone = ZoneInfo(self.time_zone)
        except ZoneInfoNotFoundError as error:
            raise ValueError("calendar time zone is unavailable") from error
        object.__setattr__(self, "_zone", zone)

        if not isinstance(self.rules, (tuple, list)) or len(self.rules) > MAX_TARIFF_CALENDAR_RULES:
            raise ValueError("up to 24 rules can be saved in each tariff calendar")
        rules = tuple(self.rules)
        if any(not isinstance(rule, TariffCalendarRule) for rule in rules):
            raise ValueError("invalid tariff calendar rule")
        if len({rule.id for rule in rules}) != len(rules):
            raise ValueError("tariff calendar rule IDs must be distinct")
        for first, second in combinations(rules, 2):
            if first.overlaps(second):
                raise ValueError(f"tariff calendar rules {first.name!r} and {second.name!r} overlap")
        object.__setattr__(self, "rules", rules)

    @classmethod
    def from_dict(cls, data: object) -> Self:
        if not isinstance(data, Mapping) or data.keys() - {"time_zone", "rules"} or "time_zone" not in data:
            raise ValueError("invalid tariff calendar fields")
        rules = data.get("rules", [])
        if not isinstance(rules, list) or len(rules) > MAX_TARIFF_CALENDAR_RULES:
            raise ValueError("up to 24 rules can be saved in each tariff calendar")
        return cls(time_zone=data["time_zone"], rules=tuple(TariffCalendarRule.from_dict(rule) for rule in rules))

    def as_dict(self) -> dict[str, object]:
        return {"time_zone": self.time_zone, "rules": [rule.as_dict() for rule in self.rules]}

    def _rule_at(self, local: datetime) -> TariffCalendarRule | None:
        return next((rule for rule in self.rules if rule.matches(local)), None)

    def resolve(self, at: datetime) -> CalendarSelection:
        """Select the local rule and the next UTC instant at which the selection changes."""
        now = as_utc(at)
        if not 2 <= now.year <= 9998:
            raise ValueError("calendar evaluation requires a UTC instant between years 2 and 9998")
        local_now = now.astimezone(self._zone)
        current = self._rule_at(local_now)
        clocks = set().union(*(rule.clocks_near(local_now.date()) for rule in self.rules))
        boundaries = {boundary for clock in clocks for boundary in _utc_boundaries(clock, self._zone)
                      if boundary > now}
        for boundary in sorted(boundaries):
            if self._rule_at(boundary.astimezone(self._zone)) is not current:
                return CalendarSelection(current, boundary)
        return CalendarSelection(current, None)
