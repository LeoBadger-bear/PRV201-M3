from pipeline.extraction import (
    DEFAULT_MODEL,
    ExtractionResult,
    extract_event,
    extract_event_from_vision,
    should_use_vision_fallback,
)
from pipeline.input_handler import AnnouncementSubmission
from pipeline.grounding import ground_event
from pipeline.standardization import standardize_event


def extract_submission(
    submission: AnnouncementSubmission,
    model: str = DEFAULT_MODEL,
    client: object | None = None,
) -> ExtractionResult:
    if (
        submission.source_type == "image"
        and should_use_vision_fallback(
            submission.ocr_status,
            tuple(submission.ocr_quality.warnings if submission.ocr_quality else ()),
        )
        and submission.original_image_reference
    ):
        result = extract_event_from_vision(
            source_id=submission.source_id,
            send_date=submission.send_date,
            raw_text=submission.raw_text,
            source_type=submission.source_type,
            image_path=submission.original_image_reference,
            model=model,
            client=client,
        )
    else:
        result = extract_event(
            source_id=submission.source_id,
            send_date=submission.send_date,
            raw_text=submission.raw_text,
            source_type=submission.source_type,
            model=model,
            client=client,
        )

    standardized = standardize_event(result.event)
    flags = list(result.review_flags)
    if result.vision_fallback_used:
        flags.append(
            "Vision-extracted values could not be text-grounded; verify every "
            "field against the original poster."
        )
    else:
        grounded = ground_event(standardized.event, submission.raw_text)
        standardized = standardize_event(grounded.event)
        flags.extend(grounded.review_flags)
    flags.extend(standardized.review_flags)
    if submission.ocr_quality:
        flags.extend(f"OCR: {warning}" for warning in submission.ocr_quality.warnings)
    flags.append("Confirm AI-extracted values against the original announcement.")
    return result.model_copy(
        update={
            "event": standardized.event,
            "review_flags": list(dict.fromkeys(flags)),
        }
    )
