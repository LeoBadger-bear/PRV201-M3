import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd

from pipeline.extraction import ExtractedEvent


_TEXT_FIELDS = (
    "event_name",
    "date",
    "time",
    "location",
    "category",
    "ticket_price",
)
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%d %B %Y",
    "%d %b %Y",
)
_ORDINAL_SUFFIX = re.compile(r"(?<=\d)(st|nd|rd|th)\b", re.IGNORECASE)


@dataclass(frozen=True)
class StandardizationResult:
    event: ExtractedEvent
    review_flags: tuple[str, ...]


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned or None


def _standardize_date(value: str | None) -> tuple[str | None, str | None]:
    if value is None:
        return None, None

    candidate = _ORDINAL_SUFFIX.sub("", value)
    candidate = re.sub(r"^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+", "", candidate, flags=re.IGNORECASE)

    for date_format in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, date_format).date().isoformat(), None
        except ValueError:
            continue

    numeric = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", candidate)
    if numeric:
        first, second, year = (int(part) for part in numeric.groups())
        if first > 12 and second <= 12:
            day, month = first, second
        elif second > 12 and first <= 12:
            month, day = first, second
        elif first == second:
            month = day = first
        else:
            return value, "Event date is ambiguous; confirm the month/day order."
        try:
            return datetime(int(year), month, day).date().isoformat(), None
        except ValueError:
            return value, "Event date is invalid; confirm it against the announcement."

    if re.search(r"\b(?:19|20)\d{2}\b", candidate):
        return value, "Event date is unrecognized or invalid; confirm it against the announcement."
    return value, "Event date is incomplete or ambiguous; confirm it against the announcement."


def _standardize_single_time(candidate: str) -> tuple[str | None, str | None]:
    if candidate == "NOON":
        return "12:00", None
    if candidate == "MIDNIGHT":
        return "00:00", None

    for time_format in ("%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
        try:
            return datetime.strptime(candidate, time_format).strftime("%H:%M"), None
        except ValueError:
            continue

    explicit = re.fullmatch(r"(\d{1,2}):([0-5]\d)", candidate)
    if explicit:
        hour = int(explicit.group(1))
        if hour <= 23:
            normalized = f"{hour:02d}:{explicit.group(2)}"
            if hour in range(1, 13):
                return candidate, "Event time has no AM/PM indicator; confirm the time."
            return normalized, None

    if re.fullmatch(r"\d{1,2}\s*(?:AM|PM)", candidate) is None:
        return candidate, "Event time is unrecognized or ambiguous; confirm it against the announcement."
    return candidate, "Event time is invalid; confirm it against the announcement."


def _standardize_time(value: str | None) -> tuple[str | None, str | None]:
    if value is None:
        return None, None

    candidate = value.upper().replace(".", "").strip()
    time_range = re.fullmatch(r"(.+?)\s*(?:\bTO\b|[-–—])\s*(.+)", candidate)
    if time_range:
        start, start_flag = _standardize_single_time(time_range.group(1).strip())
        end, end_flag = _standardize_single_time(time_range.group(2).strip())
        if start_flag or end_flag or start is None or end is None:
            return value, start_flag or end_flag
        return f"{start}–{end}", None

    normalized, flag = _standardize_single_time(candidate)
    if flag:
        return value, flag
    return normalized, flag


def standardize_event(event: ExtractedEvent) -> StandardizationResult:
    frame = pd.DataFrame([event.model_dump()])
    for field in _TEXT_FIELDS:
        frame[field] = frame[field].map(_clean_text)

    values = frame.iloc[0].to_dict()
    flags: list[str] = []
    values["date"], date_flag = _standardize_date(values["date"])
    values["time"], time_flag = _standardize_time(values["time"])
    if date_flag:
        flags.append(date_flag)
    if time_flag:
        flags.append(time_flag)

    normalized = ExtractedEvent.model_validate(values)
    return StandardizationResult(normalized, tuple(flags))
