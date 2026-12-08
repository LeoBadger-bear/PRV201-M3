import sqlite3

import pytest

from pipeline.extraction import ExtractedEvent, ExtractionResult
from pipeline.input_handler import process_text_announcement
from storage.database import (
    ReviewStateError,
    get_review_record,
    initialize_database,
    list_events,
    list_pending_reviews,
    retry_extraction_result,
    save_announcement,
    save_extraction_result,
    save_review_decision,
)


def _result(source_id: str) -> ExtractionResult:
    return ExtractionResult(
        source_id=source_id,
        send_date="2026-11-23",
        raw_text="Robotics Fair December 5 2026 at 6 PM in Engineering Hall.",
        source_type="text",
        event=ExtractedEvent(
            event_name="Robotics Fair",
            date="2026-12-05",
            time="18:00",
            location="Engineering Hall",
        ),
        model="gemma3:4b",
        processing_status="completed",
        extraction_timestamp="2026-11-23T12:00:00+00:00",
        review_flags=["Confirm values against the original."],
    )


def test_review_acceptance_persists_corrected_event_and_retrieves_it(tmp_path) -> None:
    database_path = tmp_path / "events.db"
    initialize_database(database_path)
    submission = process_text_announcement(
        "Robotics Fair December 5 2026 at 6 PM in Engineering Hall.",
        "2026-11-23",
    )
    save_announcement(submission, database_path)
    save_extraction_result(_result(submission.source_id), database_path)

    reviewed = ExtractedEvent(
        event_name="  Robotics   Fair ",
        date="December 5, 2026",
        time="6 PM",
        location="Engineering Hall",
        category="Technology",
        ticket_price="Free",
        food_provided=False,
    )
    event_id = save_review_decision(
        submission.source_id,
        "accepted",
        event=reviewed,
        database_path=database_path,
    )

    record = get_review_record(submission.source_id, database_path)
    assert record is not None
    assert record["review_status"] == "accepted"
    assert record["event_date"] == "2026-12-05"
    assert record["event_time"] == "18:00"
    assert record["reviewed_at"]
    events = list_events(
        search="Robotics",
        category="Technology",
        start_date="2026-12-01",
        end_date="2026-12-31",
        database_path=database_path,
    )
    assert len(events) == 1
    assert events[0]["id"] == event_id
    assert events[0]["food_provided"] == "false"
    assert events[0]["ticket_price"] == "Free"
    assert list_pending_reviews(database_path) == []


def test_ambiguous_date_cannot_be_accepted(tmp_path) -> None:
    database_path = tmp_path / "events.db"
    initialize_database(database_path)
    submission = process_text_announcement("Event announcement", "2026-11-23")
    save_announcement(submission, database_path)
    save_extraction_result(_result(submission.source_id), database_path)

    with pytest.raises(ValueError, match="Resolve ambiguous"):
        save_review_decision(
            submission.source_id,
            "accepted",
            event=ExtractedEvent(
                event_name="Event",
                date="04/05/2027",
            ),
            database_path=database_path,
        )

    assert len(list_pending_reviews(database_path)) == 1


def test_failed_extraction_can_be_retried_without_losing_review_state(tmp_path) -> None:
    database_path = tmp_path / "events.db"
    initialize_database(database_path)
    submission = process_text_announcement("Robotics Fair", "2026-11-23")
    save_announcement(submission, database_path)
    failed = _result(submission.source_id).model_copy(
        update={
            "event": ExtractedEvent(),
            "processing_status": "failed",
            "errors": ["Ollama unavailable"],
        }
    )
    save_extraction_result(failed, database_path)
    successful_retry = _result(submission.source_id)

    retry_extraction_result(successful_retry, database_path)
    record = get_review_record(submission.source_id, database_path)

    assert record is not None
    assert record["processing_status"] == "completed"
    assert record["event_name"] == "Robotics Fair"
    assert record["review_status"] == "pending"


def test_duplicate_and_rejection_are_recorded_without_saving_events(tmp_path) -> None:
    database_path = tmp_path / "events.db"
    initialize_database(database_path)
    accepted = process_text_announcement("Original event", "2026-11-23")
    duplicate = process_text_announcement("Repeat event", "2026-11-24")
    rejected = process_text_announcement("Unwanted event", "2026-11-25")
    for submission in (accepted, duplicate, rejected):
        save_announcement(submission, database_path)
        save_extraction_result(_result(submission.source_id), database_path)
    event_id = save_review_decision(
        accepted.source_id,
        "accepted",
        event=ExtractedEvent(event_name="Robotics Fair", date="2026-12-05"),
        database_path=database_path,
    )

    save_review_decision(
        duplicate.source_id,
        "duplicate",
        duplicate_event_id=event_id,
        database_path=database_path,
    )
    save_review_decision(
        rejected.source_id,
        "rejected",
        database_path=database_path,
    )

    assert get_review_record(duplicate.source_id, database_path)["review_status"] == "duplicate"
    assert get_review_record(duplicate.source_id, database_path)["duplicate_of_event_id"] == event_id
    assert get_review_record(rejected.source_id, database_path)["review_status"] == "rejected"
    assert len(list_events(database_path=database_path)) == 1

    with pytest.raises(ReviewStateError, match="already been"):
        save_review_decision(
            duplicate.source_id,
            "duplicate",
            duplicate_event_id=event_id,
            database_path=database_path,
        )


def test_initialize_migrates_existing_database_without_losing_rows(tmp_path) -> None:
    database_path = tmp_path / "legacy.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_name TEXT,
                date TEXT,
                time TEXT,
                location TEXT,
                category TEXT,
                ticket_price TEXT,
                food_provided TEXT,
                source_id TEXT,
                send_date TEXT,
                review_flags TEXT
            )
            """
        )
        connection.execute(
            "INSERT INTO events (event_name, date) VALUES (?, ?)",
            ("Legacy event", "2026-12-05"),
        )
        connection.execute(
            """
            CREATE TABLE announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT NOT NULL UNIQUE,
                source_type TEXT NOT NULL,
                send_date TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                original_filename TEXT,
                original_image_reference TEXT,
                ocr_status TEXT,
                ocr_warnings TEXT,
                processing_timestamp TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE extraction_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT NOT NULL UNIQUE,
                source_type TEXT NOT NULL,
                send_date TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                event_name TEXT,
                event_date TEXT,
                event_time TEXT,
                location TEXT,
                category TEXT,
                ticket_price TEXT,
                food_provided TEXT,
                processing_status TEXT NOT NULL,
                model TEXT,
                extraction_timestamp TEXT NOT NULL,
                errors TEXT,
                review_flags TEXT,
                vision_fallback_used INTEGER NOT NULL DEFAULT 0
            )
            """
        )

    initialize_database(database_path)
    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        event = connection.execute(
            "SELECT event_name, date FROM events"
        ).fetchone()
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(extraction_results)")
        }
    assert event == ("Legacy event", "2026-12-05")
    assert {"review_status", "reviewed_at", "duplicate_of_event_id"} <= columns
