from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from rapidfuzz import fuzz

from pipeline.extraction import ExtractedEvent


@dataclass(frozen=True)
class DuplicateCandidate:
    event: Mapping[str, Any]
    score: float
    reason: str


def _normalized(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def find_duplicate_candidates(
    event: ExtractedEvent,
    existing_events: Sequence[Mapping[str, Any]],
    limit: int = 5,
) -> list[DuplicateCandidate]:
    if limit <= 0 or not event.event_name or not event.date:
        return []

    candidates: list[DuplicateCandidate] = []
    title = _normalized(event.event_name)
    location = _normalized(event.location)
    time = _normalized(event.time)

    for existing in existing_events:
        existing_title = _normalized(existing.get("event_name"))
        existing_date = _normalized(existing.get("date"))
        if not existing_title or existing_date != _normalized(event.date):
            continue

        title_score = max(
            fuzz.ratio(title, existing_title),
            fuzz.token_sort_ratio(title, existing_title),
        )
        if title_score < 86:
            continue

        existing_location = _normalized(existing.get("location"))
        existing_time = _normalized(existing.get("time"))
        if location and existing_location and location != existing_location:
            continue
        if time and existing_time and time != existing_time:
            continue

        location_match = bool(location and existing_location and location == existing_location)
        time_match = bool(time and existing_time and time == existing_time)
        if title_score < 96 and not (location_match or time_match):
            continue

        support = 100 if location_match or time_match else 80
        score = round(title_score * 0.8 + support * 0.2, 1)
        reason = "Similar event name and date"
        if location_match:
            reason += "; location matches"
        elif time_match:
            reason += "; time matches"
        candidates.append(DuplicateCandidate(existing, score, reason))

    return sorted(candidates, key=lambda candidate: candidate.score, reverse=True)[:limit]
