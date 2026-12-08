from __future__ import annotations

import json
import sqlite3
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

import pipeline.input_handler as input_handler
from pipeline.duplicates import find_duplicate_candidates
from pipeline.extraction import (
    DEFAULT_MODEL,
    ExtractedEvent,
    ExtractionResult,
    OllamaUnavailableError,
)
from pipeline.input_handler import (
    AnnouncementSubmission,
    InputValidationError,
    process_text_announcement,
    process_uploaded_poster,
)
from pipeline.standardization import standardize_event
from pipeline.workflow import extract_submission
from storage.database import (
    DATABASE_PATH,
    ReviewStateError,
    get_event_details,
    get_review_record,
    initialize_database,
    list_event_cards,
    list_events,
    list_pending_reviews,
    retry_extraction_result,
    save_announcement,
    save_extraction_result,
    save_review_decision,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVALUATION_DIRECTORY = PROJECT_ROOT / "evaluation" / "evidence"


class EventDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accepted", "duplicate", "rejected"]
    event: ExtractedEvent | None = None
    duplicate_event_id: int | None = None


def _food_value(value: object) -> bool | None:
    if value is True or value == "true":
        return True
    if value is False or value == "false":
        return False
    return None


def _record_event(record: dict[str, Any]) -> ExtractedEvent:
    return ExtractedEvent(
        event_name=record.get("event_name"),
        date=record.get("event_date"),
        time=record.get("event_time"),
        location=record.get("location"),
        category=record.get("category"),
        ticket_price=record.get("ticket_price"),
        food_provided=_food_value(record.get("food_provided")),
    )


def _poster_url(source_id: object, image_reference: object) -> str | None:
    if not source_id or not image_reference:
        return None
    return f"/api/announcements/{source_id}/poster"


def _review_payload(record: dict[str, Any], database_path: Path) -> dict[str, Any]:
    event = _record_event(record)
    standardized = standardize_event(event)
    candidates = find_duplicate_candidates(
        standardized.event,
        list_events(database_path=database_path),
    )
    return {
        **record,
        "event": event.model_dump(),
        "poster_url": _poster_url(
            record.get("source_id"),
            record.get("original_image_reference"),
        ),
        "standardization_flags": list(standardized.review_flags),
        "duplicate_candidates": [
            {
                "event": dict(candidate.event),
                "score": candidate.score,
                "reason": candidate.reason,
            }
            for candidate in candidates
        ],
    }


def _failed_extraction(
    submission: AnnouncementSubmission,
    error: OllamaUnavailableError,
) -> ExtractionResult:
    return ExtractionResult(
        source_id=submission.source_id,
        send_date=submission.send_date,
        raw_text=submission.raw_text,
        source_type=submission.source_type,
        event=ExtractedEvent(),
        model=DEFAULT_MODEL,
        processing_status="failed",
        extraction_timestamp=datetime.now(timezone.utc).isoformat(),
        errors=[str(error)],
        review_flags=["Retry extraction after confirming local Ollama is available."],
    )


def _run_extraction(
    submission: AnnouncementSubmission,
    database_path: Path,
    *,
    retry: bool = False,
) -> ExtractionResult:
    try:
        result = extract_submission(submission, model=DEFAULT_MODEL)
    except OllamaUnavailableError as error:
        result = _failed_extraction(submission, error)

    if retry:
        retry_extraction_result(result, database_path)
    else:
        save_extraction_result(result, database_path)
    return result


def _poster_file(image_reference: object) -> Path:
    if not image_reference:
        raise HTTPException(status_code=404, detail="No poster is attached to this source.")
    poster_root = input_handler.POSTER_DIRECTORY.resolve()
    poster_path = Path(str(image_reference)).resolve()
    if not poster_path.is_relative_to(poster_root) or not poster_path.is_file():
        raise HTTPException(status_code=404, detail="The original poster is unavailable.")
    return poster_path


def _evaluation_metrics() -> dict[str, Any] | None:
    metrics_files = sorted(EVALUATION_DIRECTORY.glob("run-*/metrics.json"))
    for path in reversed(metrics_files):
        try:
            metrics = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if metrics.get("dataset", {}).get("synthetic") is True:
            return {
                "classification": "Synthetic evaluation",
                "evidence_path": str(path),
                "metrics": metrics,
            }
    return None


def create_app(database_path: Path | None = None) -> FastAPI:
    resolved_database_path = Path(database_path or DATABASE_PATH).resolve()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize_database(resolved_database_path)
        yield

    app = FastAPI(
        title="CampusFlow API",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:5174",
            "http://localhost:5174",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(sqlite3.Error)
    async def database_error_handler(_, error: sqlite3.Error) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": f"Database operation failed: {error}"},
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/events")
    def events(
        search: str | None = None,
        category: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        rows = list_event_cards(
            search=search,
            category=category,
            start_date=start_date,
            end_date=end_date,
            database_path=resolved_database_path,
        )
        return {
            "events": [
                {
                    **event,
                    "poster_url": _poster_url(
                        event.get("source_id"),
                        event.get("original_image_reference"),
                    ),
                }
                for event in rows
            ],
            "total": len(rows),
        }

    @app.get("/api/events/{event_id}")
    def event_detail(event_id: int) -> dict[str, Any]:
        event = get_event_details(event_id, resolved_database_path)
        if event is None:
            raise HTTPException(status_code=404, detail="Event not found.")
        event["poster_url"] = _poster_url(
            event.get("source_id"),
            event.get("original_image_reference"),
        )
        return event

    @app.get("/api/categories")
    def categories() -> dict[str, list[str]]:
        rows = list_events(database_path=resolved_database_path)
        return {
            "categories": sorted(
                {
                    str(event["category"])
                    for event in rows
                    if event.get("category")
                }
            )
        }

    @app.get("/api/review")
    def review_queue() -> dict[str, Any]:
        records = list_pending_reviews(resolved_database_path)
        return {
            "reviews": [
                _review_payload(record, resolved_database_path) for record in records
            ],
            "total": len(records),
        }

    @app.get("/api/review/{source_id}")
    def review_detail(source_id: str) -> dict[str, Any]:
        record = get_review_record(source_id, resolved_database_path)
        if record is None:
            raise HTTPException(status_code=404, detail="Announcement not found.")
        return _review_payload(record, resolved_database_path)

    @app.get("/api/announcements/{source_id}/poster")
    def announcement_poster(source_id: str) -> FileResponse:
        record = get_review_record(source_id, resolved_database_path)
        if record is None:
            raise HTTPException(status_code=404, detail="Announcement not found.")
        path = _poster_file(record.get("original_image_reference"))
        return FileResponse(path)

    @app.post("/api/announcements/text", status_code=201)
    def submit_text(payload: dict[str, str]) -> dict[str, Any]:
        try:
            submission = process_text_announcement(
                payload.get("text", ""),
                payload.get("send_date", ""),
            )
            save_announcement(submission, resolved_database_path)
            result = _run_extraction(submission, resolved_database_path)
        except InputValidationError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return {
            "source_id": submission.source_id,
            "processing_status": result.processing_status,
            "errors": result.errors,
            "review_flags": result.review_flags,
            "event": result.event.model_dump(),
        }

    @app.post("/api/announcements/poster", status_code=201)
    def submit_poster(
        send_date: str = Form(...),
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        try:
            submission = process_uploaded_poster(
                file.file.read(),
                file.filename or "",
                send_date,
            )
        except InputValidationError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except RuntimeError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

        save_announcement(submission, resolved_database_path)
        result = _run_extraction(submission, resolved_database_path)
        return {
            "source_id": submission.source_id,
            "processing_status": result.processing_status,
            "errors": result.errors,
            "review_flags": result.review_flags,
            "event": result.event.model_dump(),
            "ocr_status": submission.ocr_status,
            "ocr_quality": (
                submission.ocr_quality.__dict__ if submission.ocr_quality else None
            ),
        }

    @app.post("/api/review/{source_id}/retry")
    def retry_review(source_id: str) -> dict[str, Any]:
        record = get_review_record(source_id, resolved_database_path)
        if record is None:
            raise HTTPException(status_code=404, detail="Announcement not found.")
        submission = AnnouncementSubmission(
            source_id=str(record["source_id"]),
            source_type=str(record["source_type"]),
            send_date=str(record["send_date"]),
            raw_text=str(record["raw_text"]),
            original_filename=record.get("original_filename"),
            original_image_reference=record.get("original_image_reference"),
            ocr_status=record.get("ocr_status"),
            ocr_quality=None,
            processing_timestamp=str(record["announcement_timestamp"]),
        )
        try:
            result = _run_extraction(submission, resolved_database_path, retry=True)
        except ReviewStateError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return {
            "source_id": source_id,
            "processing_status": result.processing_status,
            "errors": result.errors,
            "review_flags": result.review_flags,
            "event": result.event.model_dump(),
        }

    @app.post("/api/review/{source_id}/decision")
    def review_decision(
        source_id: str,
        payload: EventDecisionRequest,
    ) -> dict[str, Any]:
        try:
            event_id = save_review_decision(
                source_id,
                payload.decision,
                event=payload.event,
                duplicate_event_id=payload.duplicate_event_id,
                database_path=resolved_database_path,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except ReviewStateError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return {"decision": payload.decision, "event_id": event_id}

    @app.get("/api/analytics")
    def analytics() -> dict[str, Any]:
        event_rows = list_events(database_path=resolved_database_path)
        pending = list_pending_reviews(resolved_database_path)
        by_category = Counter(
            str(event["category"])
            for event in event_rows
            if event.get("category")
        )
        today = date.today().isoformat()
        upcoming_count = sum(
            1 for event in event_rows if event.get("date") and event["date"] >= today
        )
        return {
            "live_application_data": {
                "saved_event_count": len(event_rows),
                "upcoming_event_count": upcoming_count,
                "pending_review_count": len(pending),
                "events_by_category": dict(sorted(by_category.items())),
                "events": event_rows,
            },
            "evaluation": _evaluation_metrics(),
        }

    @app.get("/api/analytics/evidence")
    def analytics_evidence() -> FileResponse:
        evidence = _evaluation_metrics()
        if evidence is None:
            raise HTTPException(status_code=404, detail="No evaluation evidence is available.")
        return FileResponse(
            Path(evidence["evidence_path"]),
            media_type="application/json",
            filename="campusflow-evaluation-metrics.json",
        )

    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    assets_directory = frontend_dist / "assets"
    if frontend_dist.is_dir() and assets_directory.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=assets_directory),
            name="frontend-assets",
        )

        @app.get("/", include_in_schema=False)
        @app.get("/{frontend_path:path}", include_in_schema=False)
        def frontend(frontend_path: str = "") -> FileResponse:
            index_file = frontend_dist / "index.html"
            if not index_file.is_file():
                raise HTTPException(status_code=404, detail="Frontend build is unavailable.")
            return FileResponse(index_file)

    return app


app = create_app()
