from dataclasses import dataclass
from datetime import date, datetime, timezone
import os
from pathlib import Path
from uuid import uuid4

import pytesseract

from pipeline.ocr import OCRQualityResult, OCRResult, extract_text_from_variants
from pipeline.preprocessing import open_poster_image, preprocess_for_ocr


SUPPORTED_EXTENSIONS = {"jpg", "jpeg", "png"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
POSTER_DIRECTORY = Path(
    os.getenv(
        "CAMPUS_POSTER_DIR",
        str(Path(__file__).resolve().parents[1] / "data" / "posters"),
    )
)


class InputValidationError(ValueError):
    pass


@dataclass(frozen=True)
class AnnouncementSubmission:
    source_id: str
    source_type: str
    send_date: str
    raw_text: str
    original_filename: str | None
    original_image_reference: str | None
    ocr_status: str | None
    ocr_quality: OCRQualityResult | None
    processing_timestamp: str


def generate_source_id() -> str:
    return str(uuid4())


def process_text_announcement(text: str, send_date: str) -> AnnouncementSubmission:
    if not text or not text.strip():
        raise InputValidationError("Announcement text cannot be empty.")
    _validate_send_date(send_date)

    timestamp = datetime.now(timezone.utc).isoformat()
    return AnnouncementSubmission(
        source_id=generate_source_id(),
        source_type="text",
        send_date=send_date,
        raw_text=text.strip(),
        original_filename=None,
        original_image_reference=None,
        ocr_status="bypassed",
        ocr_quality=None,
        processing_timestamp=timestamp,
    )


def process_uploaded_poster(
    file_bytes: bytes,
    original_filename: str,
    send_date: str,
    ocr_function=None,
) -> AnnouncementSubmission:
    if not original_filename:
        raise InputValidationError("A poster filename is required.")

    extension = original_filename.rsplit(".", 1)[-1].lower() if "." in original_filename else ""
    if extension not in SUPPORTED_EXTENSIONS:
        raise InputValidationError("Unsupported file type. Upload a JPG, JPEG, or PNG file.")
    if not file_bytes:
        raise InputValidationError("The uploaded poster is empty.")
    if len(file_bytes) > MAX_IMAGE_BYTES:
        raise InputValidationError("The uploaded poster exceeds the 10 MB size limit.")
    _validate_send_date(send_date)

    try:
        image = open_poster_image(file_bytes)
    except ValueError as error:
        raise InputValidationError(str(error)) from error

    variants = preprocess_for_ocr(image)
    ocr_result: OCRResult
    try:
        if ocr_function is None:
            ocr_result = extract_text_from_variants(
                [(variant.name, variant.image) for variant in variants]
            )
        else:
            ocr_result = extract_text_from_variants(
                [(variant.name, variant.image) for variant in variants],
                ocr_function=ocr_function,
            )
    except pytesseract.TesseractNotFoundError as error:
        raise RuntimeError(
            "Tesseract OCR is not installed or is not available on PATH. "
            "Install it with 'brew install tesseract' and try again."
        ) from error
    except pytesseract.TesseractError as error:
        raise RuntimeError("Tesseract OCR could not process the poster.") from error

    source_id = generate_source_id()
    safe_extension = extension if extension != "jpeg" else "jpg"
    POSTER_DIRECTORY.mkdir(parents=True, exist_ok=True)
    image_reference = POSTER_DIRECTORY / f"{source_id}.{safe_extension}"
    image.convert("RGB").save(image_reference)

    timestamp = datetime.now(timezone.utc).isoformat()
    return AnnouncementSubmission(
        source_id=source_id,
        source_type="image",
        send_date=send_date,
        raw_text=ocr_result.raw_text,
        original_filename=original_filename,
        original_image_reference=str(image_reference),
        ocr_status=ocr_result.status,
        ocr_quality=ocr_result.quality,
        processing_timestamp=timestamp,
    )


def _validate_send_date(send_date: str) -> None:
    try:
        parsed_date = date.fromisoformat(send_date)
    except (TypeError, ValueError) as error:
        raise InputValidationError(
            "Original announcement date must be a valid calendar date."
        ) from error
    if parsed_date.isoformat() != send_date:
        raise InputValidationError(
            "Original announcement date must use YYYY-MM-DD format."
        )
