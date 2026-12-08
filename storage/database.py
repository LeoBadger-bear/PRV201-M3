import sqlite3
from datetime import date, datetime, timezone
import os
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pipeline.extraction import ExtractedEvent
from pipeline.standardization import standardize_event

if TYPE_CHECKING:
    from pipeline.input_handler import AnnouncementSubmission
    from pipeline.extraction import ExtractionResult


DATABASE_PATH = Path(
    os.getenv(
        "CAMPUS_EVENTS_DB",
        str(Path(__file__).resolve().parents[1] / "data" / "campus_events.db"),
    )
)

_CREATE_EVENTS_TABLE = """
CREATE TABLE IF NOT EXISTS events (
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

_CREATE_ANNOUNCEMENTS_TABLE = """
CREATE TABLE IF NOT EXISTS announcements (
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

_CREATE_EXTRACTION_RESULTS_TABLE = """
CREATE TABLE IF NOT EXISTS extraction_results (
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
    vision_fallback_used INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (source_id) REFERENCES announcements(source_id)
)
"""


class ReviewStateError(ValueError):
    pass


def initialize_database(database_path: Path = DATABASE_PATH) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database_path) as connection:
        connection.execute(_CREATE_EVENTS_TABLE)
        connection.execute(_CREATE_ANNOUNCEMENTS_TABLE)
        connection.execute(_CREATE_EXTRACTION_RESULTS_TABLE)
        _add_column_if_missing(
            connection,
            "extraction_results",
            "review_status",
            "TEXT NOT NULL DEFAULT 'pending'",
        )
        _add_column_if_missing(connection, "extraction_results", "reviewed_at", "TEXT")
        _add_column_if_missing(
            connection,
            "extraction_results",
            "duplicate_of_event_id",
            "INTEGER",
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_source_id ON events (source_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_extractions_review_status "
            "ON extraction_results (review_status)"
        )


def _add_column_if_missing(
    connection: sqlite3.Connection,
    table: str,
    column: str,
    definition: str,
) -> None:
    columns = {
        row[1] for row in connection.execute(f"PRAGMA table_info({table})")
    }
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def save_announcement(
    submission: "AnnouncementSubmission",
    database_path: Path = DATABASE_PATH,
) -> int:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    warnings = ""
    if submission.ocr_quality is not None:
        warnings = "\n".join(submission.ocr_quality.warnings)

    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO announcements (
                source_id, source_type, send_date, raw_text,
                original_filename, original_image_reference,
                ocr_status, ocr_warnings, processing_timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                submission.source_id,
                submission.source_type,
                submission.send_date,
                submission.raw_text,
                submission.original_filename,
                submission.original_image_reference,
                submission.ocr_status,
                warnings or None,
                submission.processing_timestamp,
            ),
        )
        return int(cursor.lastrowid)


def save_extraction_result(
    result: "ExtractionResult",
    database_path: Path = DATABASE_PATH,
) -> int:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO extraction_results (
                source_id, source_type, send_date, raw_text,
                event_name, event_date, event_time, location,
                category, ticket_price, food_provided,
                processing_status, model, extraction_timestamp,
                errors, review_flags, vision_fallback_used
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            _extraction_values(result),
        )
        return int(cursor.lastrowid)


def retry_extraction_result(
    result: "ExtractionResult",
    database_path: Path = DATABASE_PATH,
) -> int:
    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            UPDATE extraction_results
            SET source_type = ?, send_date = ?, raw_text = ?, event_name = ?,
                event_date = ?, event_time = ?, location = ?, category = ?,
                ticket_price = ?, food_provided = ?, processing_status = ?,
                model = ?, extraction_timestamp = ?, errors = ?, review_flags = ?,
                vision_fallback_used = ?, review_status = 'pending',
                reviewed_at = NULL, duplicate_of_event_id = NULL
            WHERE source_id = ? AND review_status = 'pending'
                AND processing_status = 'failed'
            """,
            (
                *_extraction_values(result)[1:],
                result.source_id,
            ),
        )
        if cursor.rowcount != 1:
            raise ReviewStateError(
                "Only a failed, pending extraction result can be retried."
            )
        row = connection.execute(
            "SELECT id FROM extraction_results WHERE source_id = ?",
            (result.source_id,),
        ).fetchone()
        return int(row[0])


def _extraction_values(result: "ExtractionResult") -> tuple[object, ...]:
    return (
        result.source_id,
        result.source_type,
        result.send_date,
        result.raw_text,
        result.event.event_name,
        result.event.date,
        result.event.time,
        result.event.location,
        result.event.category,
        result.event.ticket_price,
        _food_value(result.event.food_provided),
        result.processing_status,
        result.model,
        result.extraction_timestamp,
        "\n".join(result.errors) or None,
        "\n".join(result.review_flags) or None,
        1 if result.vision_fallback_used else 0,
    )


def _food_value(value: bool | None) -> str | None:
    if value is None:
        return None
    return "true" if value else "false"


def _review_record_query() -> str:
    return """
        SELECT
            r.source_id, r.source_type, r.send_date, r.raw_text,
            r.event_name, r.event_date, r.event_time, r.location,
            r.category, r.ticket_price, r.food_provided,
            r.processing_status, r.model, r.extraction_timestamp,
            r.errors, r.review_flags, r.vision_fallback_used,
            r.review_status, r.reviewed_at, r.duplicate_of_event_id,
            a.original_filename, a.original_image_reference,
            a.ocr_status, a.ocr_warnings,
            a.processing_timestamp AS announcement_timestamp
        FROM extraction_results AS r
        LEFT JOIN announcements AS a ON a.source_id = r.source_id
    """


def _record_to_dict(row: sqlite3.Row) -> dict[str, object]:
    result = dict(row)
    for field in ("errors", "review_flags", "ocr_warnings"):
        value = result[field]
        result[field] = value.splitlines() if value else []
    return result


def list_pending_reviews(database_path: Path = DATABASE_PATH) -> list[dict[str, object]]:
    with sqlite3.connect(database_path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            _review_record_query()
            + " WHERE r.review_status = ? ORDER BY r.extraction_timestamp DESC",
            ("pending",),
        ).fetchall()
    return [_record_to_dict(row) for row in rows]


def get_review_record(
    source_id: str,
    database_path: Path = DATABASE_PATH,
) -> dict[str, object] | None:
    with sqlite3.connect(database_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            _review_record_query() + " WHERE r.source_id = ?",
            (source_id,),
        ).fetchone()
    return _record_to_dict(row) if row else None


def list_events(
    search: str | None = None,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    database_path: Path = DATABASE_PATH,
) -> list[dict[str, object]]:
    query = """
        SELECT id, event_name, date, time, location, category, ticket_price,
               food_provided, source_id, send_date, review_flags
        FROM events
        WHERE 1 = 1
    """
    parameters: list[object] = []
    if search and search.strip():
        term = f"%{search.strip()}%"
        query += " AND (event_name LIKE ? OR location LIKE ? OR category LIKE ?)"
        parameters.extend((term, term, term))
    if category and category.strip():
        query += " AND category = ?"
        parameters.append(category.strip())
    if start_date:
        query += " AND date >= ?"
        parameters.append(start_date)
    if end_date:
        query += " AND date <= ?"
        parameters.append(end_date)
    query += " ORDER BY date, time, event_name"

    with sqlite3.connect(database_path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def list_event_cards(
    search: str | None = None,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    database_path: Path = DATABASE_PATH,
) -> list[dict[str, object]]:
    events = list_events(
        search=search,
        category=category,
        start_date=start_date,
        end_date=end_date,
        database_path=database_path,
    )
    source_ids = [event["source_id"] for event in events if event["source_id"]]
    if not source_ids:
        return events

    placeholders = ", ".join("?" for _ in source_ids)
    with sqlite3.connect(database_path) as connection:
        image_rows = connection.execute(
            "SELECT source_id, original_image_reference FROM announcements "
            f"WHERE source_id IN ({placeholders})",
            source_ids,
        ).fetchall()
    image_references = {source_id: reference for source_id, reference in image_rows}
    for event in events:
        event["original_image_reference"] = image_references.get(event["source_id"])
    return events


def get_event_details(
    event_id: int,
    database_path: Path = DATABASE_PATH,
) -> dict[str, object] | None:
    with sqlite3.connect(database_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT
                e.id, e.event_name, e.date, e.time, e.location, e.category,
                e.ticket_price, e.food_provided, e.source_id, e.send_date,
                e.review_flags, a.source_type, a.raw_text, a.original_filename,
                a.original_image_reference
            FROM events AS e
            LEFT JOIN announcements AS a ON a.source_id = e.source_id
            WHERE e.id = ?
            """,
            (event_id,),
        ).fetchone()
    return dict(row) if row else None


def save_review_decision(
    source_id: str,
    decision: Literal["accepted", "duplicate", "rejected"],
    event: ExtractedEvent | None = None,
    duplicate_event_id: int | None = None,
    database_path: Path = DATABASE_PATH,
) -> int | None:
    if decision == "accepted":
        if event is None:
            raise ValueError("An event is required to accept a review.")
        standardized = standardize_event(event)
        if standardized.review_flags:
            raise ValueError("Resolve ambiguous event values before accepting.")
        event = standardized.event
        if not event.event_name or not event.date:
            raise ValueError("An event name and unambiguous date are required to accept.")
        try:
            date.fromisoformat(event.date)
        except ValueError as error:
            raise ValueError("A valid event date is required to accept.") from error
    elif decision == "duplicate":
        if duplicate_event_id is None:
            raise ValueError("Choose the existing event this announcement duplicates.")
    elif decision != "rejected":
        raise ValueError(f"Unsupported review decision: {decision}")

    with sqlite3.connect(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        review = connection.execute(
            "SELECT review_status FROM extraction_results WHERE source_id = ?",
            (source_id,),
        ).fetchone()
        if review is None:
            raise ReviewStateError("No extraction result exists for this announcement.")
        if review[0] != "pending":
            raise ReviewStateError(f"This announcement has already been {review[0]}.")

        if decision == "duplicate":
            duplicate = connection.execute(
                "SELECT id FROM events WHERE id = ?",
                (duplicate_event_id,),
            ).fetchone()
            if duplicate is None:
                raise ReviewStateError("The selected existing event no longer exists.")

        event_id: int | None = None
        if decision == "accepted":
            already_saved = connection.execute(
                "SELECT id FROM events WHERE source_id = ? LIMIT 1",
                (source_id,),
            ).fetchone()
            if already_saved:
                raise ReviewStateError("This announcement already has a saved event.")

            if event is None:
                raise ValueError("An event is required to accept a review.")
            cursor = connection.execute(
                """
                INSERT INTO events (
                    event_name, date, time, location, category, ticket_price,
                    food_provided, source_id, send_date, review_flags
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_name,
                    event.date,
                    event.time,
                    event.location,
                    event.category,
                    event.ticket_price,
                    _food_value(event.food_provided),
                    source_id,
                    connection.execute(
                        "SELECT send_date FROM extraction_results WHERE source_id = ?",
                        (source_id,),
                    ).fetchone()[0],
                    None,
                ),
            )
            event_id = int(cursor.lastrowid)
            connection.execute(
                """
                UPDATE extraction_results
                SET event_name = ?, event_date = ?, event_time = ?, location = ?,
                    category = ?, ticket_price = ?, food_provided = ?,
                    review_status = ?, reviewed_at = ?
                WHERE source_id = ?
                """,
                (
                    event.event_name,
                    event.date,
                    event.time,
                    event.location,
                    event.category,
                    event.ticket_price,
                    _food_value(event.food_provided),
                    decision,
                    datetime.now(timezone.utc).isoformat(),
                    source_id,
                ),
            )
        else:
            connection.execute(
                """
                UPDATE extraction_results
                SET review_status = ?, reviewed_at = ?, duplicate_of_event_id = ?
                WHERE source_id = ?
                """,
                (
                    decision,
                    datetime.now(timezone.utc).isoformat(),
                    duplicate_event_id if decision == "duplicate" else None,
                    source_id,
                ),
            )
    return event_id


if __name__ == "__main__":
    initialize_database()
    print(f"Initialized SQLite database at {DATABASE_PATH}")
