import io
import shutil
import sqlite3
from pathlib import Path

import pytest
import pytesseract
from PIL import Image, ImageDraw

from pipeline.input_handler import (
    InputValidationError,
    process_text_announcement,
    process_uploaded_poster,
)
from pipeline.ocr import assess_ocr_quality, extract_text_from_variants
from storage.database import initialize_database, save_announcement


def png_bytes(text: str = "", size: tuple[int, int] = (900, 300)) -> bytes:
    image = Image.new("RGB", size, "white")
    if text:
        drawing = ImageDraw.Draw(image)
        drawing.text((40, 110), text, fill="black")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_valid_text_announcement() -> None:
    submission = process_text_announcement(
        "Coding Club meets Friday at 6 PM in Room 204.",
        "2026-11-20",
    )
    assert submission.source_type == "text"
    assert submission.raw_text == "Coding Club meets Friday at 6 PM in Room 204."
    assert submission.ocr_status == "bypassed"


def test_empty_text_rejected() -> None:
    with pytest.raises(InputValidationError, match="cannot be empty"):
        process_text_announcement("   ", "2026-11-20")


def test_valid_image_upload_with_mock_ocr(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        "pipeline.input_handler.POSTER_DIRECTORY",
        tmp_path / "posters",
    )
    submission = process_uploaded_poster(
        png_bytes(),
        "poster.png",
        "2026-11-20",
        ocr_function=lambda _image: "Campus Art Fair Friday 6 PM Main Hall",
    )
    assert submission.source_type == "image"
    assert submission.original_filename == "poster.png"
    assert "Campus Art Fair" in submission.raw_text
    assert submission.original_image_reference is not None
    assert Path(submission.original_image_reference).exists()


def test_invalid_image_rejected() -> None:
    with pytest.raises(InputValidationError, match="could not be opened"):
        process_uploaded_poster(b"not an image", "bad.png", "2026-11-20")


def test_unsupported_file_type_rejected() -> None:
    with pytest.raises(InputValidationError, match="Unsupported file type"):
        process_uploaded_poster(png_bytes(), "poster.gif", "2026-11-20")


def test_ocr_extraction_with_mocked_variant_results() -> None:
    image = Image.new("RGB", (100, 100), "white")
    result = extract_text_from_variants(
        [("original", image), ("processed", image)],
        ocr_function=lambda _image: "Robotics Club Demo 4 PM Engineering Lab",
    )
    assert "Robotics Club Demo" in result.raw_text
    assert result.status == "completed"


@pytest.mark.parametrize(
    "text,warning_fragment",
    [
        ("", "No readable text"),
        ("abc", "Very little readable text"),
        ("@@@@@@%%%####", "No readable text"),
    ],
)
def test_low_quality_ocr_detection(text: str, warning_fragment: str) -> None:
    quality = assess_ocr_quality(text)
    assert any(warning_fragment in warning for warning in quality.warnings)


def test_low_tesseract_confidence_marks_ocr_for_review() -> None:
    quality = assess_ocr_quality(
        "Campus Music Night January 29 2027 at Student Center",
        average_confidence=18.39,
    )

    assert quality.average_confidence == 18.39
    assert any("confidence is low" in warning for warning in quality.warnings)


def test_variant_ocr_confidence_can_trigger_fallback_quality_status() -> None:
    image = Image.new("RGB", (100, 100), "white")
    result = extract_text_from_variants(
        [("original", image)],
        ocr_function=lambda _image: "Campus Music Night January 29 2027",
        confidence_function=lambda _image: 18.39,
    )

    assert result.status == "low_quality"
    assert any("confidence is low" in warning for warning in result.quality.warnings)


def test_rotated_ocr_orientation_triggers_fallback_quality_status() -> None:
    image = Image.new("RGB", (100, 100), "white")
    result = extract_text_from_variants(
        [("original", image)],
        ocr_function=lambda _image: "Campus Music Night January 29 2027",
        orientation_function=lambda _image: 90,
    )

    assert result.status == "low_quality"
    assert result.quality.orientation_rotation == 90
    assert any("rotated text" in warning for warning in result.quality.warnings)


def test_source_ids_are_unique() -> None:
    first = process_text_announcement("First announcement", "2026-11-20")
    second = process_text_announcement("Second announcement", "2026-11-20")
    assert first.source_id != second.source_id


def test_database_persistence(tmp_path: Path) -> None:
    database_path = tmp_path / "campus_events.db"
    initialize_database(database_path)
    submission = process_text_announcement("Dance Club meeting tonight.", "2026-11-20")
    save_announcement(submission, database_path)

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT source_id, source_type, send_date, raw_text, ocr_status
            FROM announcements
            """
        ).fetchone()

    assert row is not None
    assert row[0] == submission.source_id
    assert row[1] == "text"
    assert row[2] == "2026-11-20"
    assert row[3] == submission.raw_text
    assert row[4] == "bypassed"


def test_real_tesseract_smoke_test_when_installed() -> None:
    if shutil.which("tesseract") is None:
        pytest.skip("Tesseract is not installed.")

    image = Image.new("RGB", (900, 300), "white")
    drawing = ImageDraw.Draw(image)
    drawing.text((40, 110), "CAMPUS EVENT: ROBOTICS FAIR", fill="black")
    text = pytesseract.image_to_string(image)
    assert "ROBOTICS" in text.upper()
