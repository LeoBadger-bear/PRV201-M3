import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from ollama import ResponseError

from pipeline.extraction import (
    DEFAULT_MODEL,
    ExtractedEvent,
    OllamaUnavailableError,
    extract_event,
    extract_event_from_vision,
    should_use_vision_fallback,
)
from pipeline.input_handler import process_text_announcement
from storage.database import initialize_database, save_extraction_result


def response(content: str) -> SimpleNamespace:
    return SimpleNamespace(message=SimpleNamespace(content=content))


def test_complete_announcement_extraction() -> None:
    content = (
        '{"event_name":"Robotics Fair","date":"2026-12-05","time":"18:00",'
        '"location":"Engineering Hall","category":"Technology","ticket_price":"Free",'
        '"food_provided":true}'
    )
    client = Mock()
    client.chat.return_value = response(content)

    result = extract_event(
        "source-1", "2026-11-23", "Robotics Fair on December 5...", "text",
        client=client,
    )

    assert result.processing_status == "completed"
    assert result.event.event_name == "Robotics Fair"
    assert result.event.ticket_price == "Free"
    assert result.event.food_provided is True


def test_missing_location_is_null() -> None:
    client = Mock()
    client.chat.return_value = response(
        '{"event_name":"Chess Night","date":"2026-11-27","time":"19:00",'
        '"location":null,"category":"Games","ticket_price":null,"food_provided":null}'
    )
    result = extract_event("source-2", "2026-11-23", "Chess Night", "text", client=client)
    assert result.event.location is None
    assert "missing location" in result.review_flags


def test_missing_ticket_price_is_not_inferred_as_free() -> None:
    client = Mock()
    client.chat.return_value = response(
        '{"event_name":"Jazz Night","date":"2026-11-28","time":null,'
        '"location":"Music Hall","category":"Music","ticket_price":null,"food_provided":null}'
    )
    result = extract_event("source-3", "2026-11-23", "Jazz Night", "text", client=client)
    assert result.event.ticket_price is None


def test_free_event_with_explicit_food() -> None:
    client = Mock()
    client.chat.return_value = response(
        '{"event_name":"Welcome Fair","date":"2026-11-24","time":"12:00",'
        '"location":"Quad","category":"Social","ticket_price":"Free","food_provided":true}'
    )
    result = extract_event("source-4", "2026-11-23", "Free event. Pizza is served.", "text", client=client)
    assert result.event.ticket_price == "Free"
    assert result.event.food_provided is True


def test_ambiguous_relative_date_is_review_flagged() -> None:
    client = Mock()
    client.chat.return_value = response(
        '{"event_name":"Club Meetup","date":null,"time":null,'
        '"location":"Student Center","category":null,"ticket_price":null,"food_provided":null}'
    )
    result = extract_event("source-5", "2026-11-23", "Meet soon in the Student Center", "text", client=client)
    assert result.event.date is None
    assert "event date missing or ambiguous" in result.review_flags


def test_invalid_api_response_returns_failed_result() -> None:
    client = Mock()
    client.chat.return_value = response("not valid json")
    result = extract_event("source-6", "2026-11-23", "Test", "text", client=client)
    assert result.processing_status == "failed"
    assert result.event == ExtractedEvent()
    assert result.review_flags


def test_ollama_unavailable_error() -> None:
    client = Mock()
    client.chat.side_effect = httpx.ConnectError("connection refused")
    with pytest.raises(OllamaUnavailableError):
        extract_event("source-7", "2026-11-23", "Test", "text", client=client, max_retries=0)


def test_model_missing_error() -> None:
    client = Mock()
    client.chat.side_effect = ResponseError("model not found")
    with pytest.raises(OllamaUnavailableError, match="ollama pull gemma3:4b"):
        extract_event("source-8", "2026-11-23", "Test", "text", client=client, max_retries=0)


def test_ocr_to_llm_integration_with_mock() -> None:
    submission = process_text_announcement("Tournament starts Friday at 5 PM.", "2026-11-23")
    client = Mock()
    client.chat.return_value = response(
        '{"event_name":"Tournament","date":"2026-11-27","time":"17:00",'
        '"location":null,"category":"Sports","ticket_price":null,"food_provided":null}'
    )
    result = extract_event(
        submission.source_id,
        submission.send_date,
        submission.raw_text,
        submission.source_type,
        client=client,
    )
    assert result.raw_text == submission.raw_text
    assert result.event.event_name == "Tournament"


def test_vision_fallback_routing_for_low_quality(tmp_path) -> None:
    image = tmp_path / "poster.png"
    image.write_bytes(b"local image bytes")
    assert should_use_vision_fallback("low_quality", ("poor OCR",))

    client = Mock()
    client.chat.return_value = response(
        '{"event_name":"Poster Event","date":null,"time":null,'
        '"location":null,"category":null,"ticket_price":null,"food_provided":null}'
    )
    result = extract_event_from_vision(
        "source-10", "2026-11-23", "poor OCR", "image",
        str(image), client=client,
    )
    assert result.vision_fallback_used is True
    assert result.processing_status == "completed"


def test_database_persistence_after_extraction(tmp_path) -> None:
    database_path = tmp_path / "campus.db"
    initialize_database(database_path)
    submission = process_text_announcement("Writing workshop Thursday.", "2026-11-23")
    client = Mock()
    client.chat.return_value = response(
        '{"event_name":"Writing Workshop","date":null,"time":null,'
        '"location":null,"category":"Academic","ticket_price":null,"food_provided":null}'
    )

    save_extraction_result(
        extract_event(
            submission.source_id,
            submission.send_date,
            submission.raw_text,
            submission.source_type,
            client=client,
        ),
        database_path,
    )

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT source_id, event_name, processing_status, model "
            "FROM extraction_results"
        ).fetchone()
    assert row == (submission.source_id, "Writing Workshop", "completed", DEFAULT_MODEL)
