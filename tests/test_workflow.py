from types import SimpleNamespace
from unittest.mock import Mock

from pipeline.extraction import ExtractedEvent
from pipeline.grounding import ground_event
from pipeline.input_handler import AnnouncementSubmission, process_text_announcement
from pipeline.workflow import extract_submission


def test_workflow_standardizes_and_requires_human_confirmation() -> None:
    client = Mock()
    client.chat.return_value = SimpleNamespace(
        message=SimpleNamespace(
            content=(
                '{"event_name":"  Study Night ","date":"December 5, 2026",'
                '"time":"6 PM","location":" Library ","category":null,'
                '"ticket_price":null,"food_provided":null}'
            )
        )
    )
    submission = process_text_announcement(
        "Study Night December 5, 2026 at 6 PM in the Library.",
        "2026-11-23",
    )

    result = extract_submission(submission, client=client)

    assert result.processing_status == "completed"
    assert result.event.event_name == "Study Night"
    assert result.event.date == "2026-12-05"
    assert result.event.time == "18:00"
    assert result.event.location == "Library"
    assert any("Confirm AI-extracted values" in flag for flag in result.review_flags)


def test_invalid_structured_response_is_retried() -> None:
    client = Mock()
    client.chat.side_effect = [
        SimpleNamespace(message=SimpleNamespace(content='{"event_name": 5}')),
        SimpleNamespace(
            message=SimpleNamespace(
                content=(
                    '{"event_name":"Reading Group","date":"2026-12-05",'
                    '"time":null,"location":null,"category":null,'
                    '"ticket_price":null,"food_provided":null}'
                )
            )
        ),
    ]
    submission = process_text_announcement("Reading Group", "2026-11-23")

    result = extract_submission(submission, client=client)

    assert client.chat.call_count == 2
    assert result.processing_status == "completed"
    assert result.event.event_name == "Reading Group"


def test_model_cannot_resolve_ambiguous_numeric_source_date() -> None:
    client = Mock()
    client.chat.return_value = SimpleNamespace(
        message=SimpleNamespace(
            content=(
                '{"event_name":"Club Meetup","date":"2027-05-06",'
                '"time":null,"location":null,"category":null,'
                '"ticket_price":null,"food_provided":null}'
            )
        )
    )
    submission = process_text_announcement(
        "Club Meetup is on 05/06/2027.",
        "2027-04-01",
    )

    result = extract_submission(submission, client=client)

    assert result.event.date == "05/06/2027"
    assert any("ambiguous numeric date" in flag for flag in result.review_flags)


def test_ambiguous_source_date_is_flagged_even_if_model_returns_null() -> None:
    client = Mock()
    client.chat.return_value = SimpleNamespace(
        message=SimpleNamespace(
            content=(
                '{"event_name":"Astronomy Club","date":null,"time":null,'
                '"location":null,"category":null,"ticket_price":null,'
                '"food_provided":null}'
            )
        )
    )
    submission = process_text_announcement(
        "Astronomy Club meets on 05/06/2027.",
        "2027-01-01",
    )

    result = extract_submission(submission, client=client)

    assert result.event.date == "05/06/2027"
    assert any("ambiguous numeric date" in flag for flag in result.review_flags)


def test_unsupported_model_fields_are_removed_before_review() -> None:
    client = Mock()
    client.chat.return_value = SimpleNamespace(
        message=SimpleNamespace(
            content=(
                '{"event_name":"Chess Club meetup","date":null,"time":null,'
                '"location":"Grand Ballroom","category":"Social",'
                '"ticket_price":"Free","food_provided":false}'
            )
        )
    )
    submission = process_text_announcement(
        "Chess Club members will gather for an informal meetup.",
        "2026-12-01",
    )

    result = extract_submission(submission, client=client)

    assert result.event.event_name == "Chess Club meetup"
    assert result.event.date is None
    assert result.event.location is None
    assert result.event.category is None
    assert result.event.ticket_price is None
    assert result.event.food_provided is None
    assert len(result.review_flags) >= 5


def test_free_price_is_not_supported_by_free_food_context() -> None:
    client = Mock()
    client.chat.return_value = SimpleNamespace(
        message=SimpleNamespace(
            content=(
                '{"event_name":"Food Night","date":"2026-12-05",'
                '"time":null,"location":null,"category":null,'
                '"ticket_price":"Free","food_provided":null}'
            )
        )
    )
    submission = process_text_announcement(
        "Food Night is on December 5, 2026. Free pizza will be provided; "
        "admission costs $10.",
        "2026-12-01",
    )

    result = extract_submission(submission, client=client)

    assert result.event.ticket_price is None
    assert any("ticket price was not explicitly supported" in flag for flag in result.review_flags)


def test_explicit_free_admission_and_offered_food_are_preserved() -> None:
    client = Mock()
    client.chat.return_value = SimpleNamespace(
        message=SimpleNamespace(
            content=(
                '{"event_name":"Garden Party","date":"2026-12-05",'
                '"time":null,"location":null,"category":null,'
                '"ticket_price":"Free","food_provided":true}'
            )
        )
    )
    submission = process_text_announcement(
        "Garden Party is December 5, 2026. Admission is free and pizza will be provided.",
        "2026-12-01",
    )

    result = extract_submission(submission, client=client)

    assert result.event.ticket_price == "Free"
    assert result.event.food_provided is True


def test_vision_fallback_values_survive_poor_ocr_and_are_flagged(tmp_path) -> None:
    client = Mock()
    client.chat.return_value = SimpleNamespace(
        message=SimpleNamespace(
            content=(
                '{"event_name":"Garden Seed Exchange","date":"2027-03-10",'
                '"time":"10:00 AM","location":"Garden Pavilion",'
                '"category":"Community","ticket_price":null,'
                '"food_provided":null}'
            )
        )
    )
    image_path = tmp_path / "poor-ocr.png"
    image_path.write_bytes(b"test image placeholder")
    submission = AnnouncementSubmission(
        source_id="vision-source",
        source_type="image",
        send_date="2027-01-01",
        raw_text="uoissilupe 3eJ4\nYSLNAO LNAGNLS",
        original_filename="poor-ocr.png",
        original_image_reference=str(image_path),
        ocr_status="low_quality",
        ocr_quality=None,
        processing_timestamp="2027-01-01T00:00:00+00:00",
    )

    result = extract_submission(submission, client=client)

    assert result.vision_fallback_used is True
    assert result.event.event_name == "Garden Seed Exchange"
    assert result.event.date == "2027-03-10"
    assert result.event.location == "Garden Pavilion"
    assert any("could not be text-grounded" in flag for flag in result.review_flags)


def test_popcorn_offer_is_recognized_as_explicit_food() -> None:
    grounded = ground_event(
        ExtractedEvent(food_provided=True),
        "Popcorn will be provided at the screening.",
    )

    assert grounded.event.food_provided is True
    assert not grounded.review_flags
