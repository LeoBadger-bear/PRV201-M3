from pipeline.duplicates import find_duplicate_candidates
from pipeline.extraction import ExtractedEvent
from pipeline.standardization import standardize_event


def test_standardizes_text_and_unambiguous_date_and_time() -> None:
    result = standardize_event(
        ExtractedEvent(
            event_name="  Robotics   Night ",
            date="Friday, December 5th, 2026",
            time="6:30 PM",
            location=" Engineering\nHall ",
            category="   Technology ",
            ticket_price=" ",
        )
    )

    assert result.event.event_name == "Robotics Night"
    assert result.event.date == "2026-12-05"
    assert result.event.time == "18:30"
    assert result.event.location == "Engineering Hall"
    assert result.event.category == "Technology"
    assert result.event.ticket_price is None
    assert result.review_flags == ()


def test_ambiguous_dates_and_times_are_preserved_and_flagged() -> None:
    result = standardize_event(
        ExtractedEvent(date="04/05/2027", time="6:30")
    )

    assert result.event.date == "04/05/2027"
    assert result.event.time == "6:30"
    assert len(result.review_flags) == 2
    assert any("month/day order" in flag for flag in result.review_flags)
    assert any("AM/PM" in flag for flag in result.review_flags)


def test_standardizes_explicit_time_ranges_without_guessing() -> None:
    result = standardize_event(
        ExtractedEvent(time="6:30 PM to 8:00 PM")
    )

    assert result.event.time == "18:30–20:00"
    assert result.review_flags == ()


def test_time_ranges_without_explicit_meridiem_remain_flagged() -> None:
    result = standardize_event(
        ExtractedEvent(time="6:30 to 8:00 PM")
    )

    assert result.event.time == "6:30 to 8:00 PM"
    assert len(result.review_flags) == 1
    assert "AM/PM" in result.review_flags[0]


def test_duplicate_candidates_need_matching_date_and_supporting_fields() -> None:
    existing = [
        {
            "id": 1,
            "event_name": "Campus Robotics Showcase",
            "date": "2026-12-05",
            "time": "18:00",
            "location": "Engineering Hall",
        },
        {
            "id": 2,
            "event_name": "Campus Robotics Showcase",
            "date": "2026-12-12",
            "time": "18:00",
            "location": "Engineering Hall",
        },
        {
            "id": 3,
            "event_name": "Campus Robotics Showcase",
            "date": "2026-12-05",
            "time": "18:00",
            "location": "Library",
        },
        {
            "id": 4,
            "event_name": "Campus Robotics",
            "date": "2026-12-05",
            "time": None,
            "location": None,
        },
    ]

    candidates = find_duplicate_candidates(
        ExtractedEvent(
            event_name="Campus Robotics Showcase",
            date="2026-12-05",
            time="18:00",
            location="Engineering Hall",
        ),
        existing,
    )

    assert [candidate.event["id"] for candidate in candidates] == [1]
    assert candidates[0].score >= 90


def test_duplicate_detection_requires_a_resolved_event_date() -> None:
    assert find_duplicate_candidates(
        ExtractedEvent(event_name="Exact Event", date=None),
        [{"event_name": "Exact Event", "date": "2026-12-05"}],
    ) == []
