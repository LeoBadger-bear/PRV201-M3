from __future__ import annotations

import io
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

import api.main as api_module
from api.main import create_app
from pipeline.extraction import ExtractedEvent, ExtractionResult


def _completed_extraction(submission, **_kwargs):
    return ExtractionResult(
        source_id=submission.source_id,
        send_date=submission.send_date,
        raw_text=submission.raw_text,
        source_type=submission.source_type,
        event=ExtractedEvent(
            event_name="Robotics Demo Night",
            date="2027-01-14",
            time="6:30 PM",
            location="Engineering Hall",
            category="Technology",
            ticket_price="Free",
            food_provided=None,
        ),
        model="gemma3:4b",
        processing_status="completed",
        extraction_timestamp=datetime.now(timezone.utc).isoformat(),
    )


def test_text_submission_review_accept_and_search_use_isolated_database(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(api_module, "extract_submission", _completed_extraction)
    with TestClient(create_app(tmp_path / "events.sqlite")) as client:
        response = client.post(
            "/api/announcements/text",
            json={
                "text": (
                    "Robotics Demo Night is January 14, 2027 at 6:30 PM "
                    "in Engineering Hall. Category: Technology."
                ),
                "send_date": "2027-01-01",
            },
        )

        assert response.status_code == 201
        source_id = response.json()["source_id"]
        review = client.get(f"/api/review/{source_id}")
        assert review.status_code == 200
        assert review.json()["event"]["event_name"] == "Robotics Demo Night"
        assert review.json()["duplicate_candidates"] == []

        accepted = client.post(
            f"/api/review/{source_id}/decision",
            json={
                "decision": "accepted",
                "event": {
                    "event_name": "Robotics Demo Night",
                    "date": "2027-01-14",
                    "time": "18:30",
                    "location": "Engineering Hall",
                    "category": "Technology",
                    "ticket_price": "Free",
                    "food_provided": None,
                },
            },
        )
        assert accepted.status_code == 200
        event_id = accepted.json()["event_id"]

        filtered = client.get(
            "/api/events",
            params={"search": "Engineering", "category": "Technology"},
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert filtered.json()["events"][0]["id"] == event_id
        detail = client.get(f"/api/events/{event_id}")
        assert detail.status_code == 200
        assert detail.json()["event_name"] == "Robotics Demo Night"
        assert detail.json()["food_provided"] is None
        assert client.get("/api/events/9999").status_code == 404

        duplicate = client.post(
            "/api/announcements/text",
            json={
                "text": (
                    "Robotics Demo Night is January 14, 2027 at 6:30 PM "
                    "in Engineering Hall. Category: Technology."
                ),
                "send_date": "2027-01-02",
            },
        )
        duplicate_id = duplicate.json()["source_id"]
        duplicate_review = client.get(f"/api/review/{duplicate_id}").json()
        assert len(duplicate_review["duplicate_candidates"]) == 1
        marked = client.post(
            f"/api/review/{duplicate_id}/decision",
            json={
                "decision": "duplicate",
                "duplicate_event_id": event_id,
            },
        )
        assert marked.status_code == 200
        assert client.get("/api/events").json()["total"] == 1
        assert client.get("/api/review").json()["total"] == 0


def test_text_submission_validation_returns_actionable_error(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "events.sqlite")) as client:
        response = client.post(
            "/api/announcements/text",
            json={"text": "   ", "send_date": "2027-01-01"},
        )

        assert response.status_code == 422
        assert "cannot be empty" in response.json()["detail"]


def test_review_reject_persists_without_creating_event(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(api_module, "extract_submission", _completed_extraction)
    with TestClient(create_app(tmp_path / "events.sqlite")) as client:
        submitted = client.post(
            "/api/announcements/text",
            json={"text": "A campus announcement.", "send_date": "2027-01-01"},
        )
        source_id = submitted.json()["source_id"]

        decision = client.post(
            f"/api/review/{source_id}/decision",
            json={"decision": "rejected"},
        )

        assert decision.status_code == 200
        assert client.get("/api/events").json()["total"] == 0


def test_poster_submission_uses_real_ocr_and_serves_saved_poster(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(api_module, "extract_submission", _completed_extraction)
    monkeypatch.setattr(
        api_module.input_handler,
        "POSTER_DIRECTORY",
        tmp_path / "posters",
    )
    image = Image.new("RGB", (1100, 360), "white")
    ImageDraw.Draw(image).text((40, 100), "Campus Robotics Event January 2027", fill="black")
    content = io.BytesIO()
    image.save(content, format="PNG")

    with TestClient(create_app(tmp_path / "events.sqlite")) as client:
        response = client.post(
            "/api/announcements/poster",
            data={"send_date": "2027-01-01"},
            files={"file": ("event.png", content.getvalue(), "image/png")},
        )

        assert response.status_code == 201
        payload = response.json()
        assert payload["ocr_status"] in {"completed", "low_quality"}
        poster = client.get(f"/api/announcements/{payload['source_id']}/poster")
        assert poster.status_code == 200
        assert poster.headers["content-type"] == "image/png"
