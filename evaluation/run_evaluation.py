from __future__ import annotations

import argparse
import csv
import json
import logging
import platform
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import ollama
import pytesseract

from pipeline.duplicates import find_duplicate_candidates
from pipeline.extraction import DEFAULT_MODEL, ExtractedEvent, ExtractionResult
from pipeline.input_handler import (
    AnnouncementSubmission,
    process_text_announcement,
    process_uploaded_poster,
)
from pipeline.workflow import extract_submission
from storage.database import (
    DATABASE_PATH,
    initialize_database,
    list_pending_reviews,
    save_announcement,
    save_extraction_result,
)


DATASET_PATH = Path(__file__).with_name("dataset.json")
FIELDS = (
    "event_name",
    "date",
    "time",
    "location",
    "category",
    "ticket_price",
    "food_provided",
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the real local Gemma/Tesseract campus event evaluation."
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Evidence output directory (defaults to a timestamped evaluation/evidence folder).",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help="Local Ollama model; evaluation requires gemma3:4b.",
    )
    args = parser.parse_args()
    if args.model != "gemma3:4b":
        parser.error("This evaluation requires the configured gemma3:4b model.")
    if args.output is None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        args.output = PROJECT_ROOT / "evaluation" / "evidence" / f"run-{stamp}"
    elif not args.output.is_absolute():
        args.output = PROJECT_ROOT / args.output
    return args


def _load_dataset() -> dict[str, Any]:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    if len(dataset["announcements"]) < 30:
        raise ValueError("Evaluation dataset must contain at least 30 cases.")
    identifiers = [case["id"] for case in dataset["announcements"]]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Evaluation case IDs must be unique.")
    known_ids = set(identifiers)
    if any(
        pair["left"] not in known_ids or pair["right"] not in known_ids
        for pair in dataset["duplicate_pairs"]
    ):
        raise ValueError("Every duplicate pair must refer to dataset cases.")
    return dataset


def _load_font(size: int) -> ImageFont.ImageFont:
    candidates = (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for candidate in candidates:
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default(size=size)


def _render_poster(case: dict[str, Any], directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    font = _load_font(48)
    image = Image.new("RGB", (1500, 1150), "white")
    draw = ImageDraw.Draw(image)
    y = 90
    for line in case["poster_lines"]:
        draw.text((90, y), line, fill="black", font=font)
        y += 135
    rotation = int(case.get("poster_rotation", 0))
    if rotation:
        image = image.rotate(rotation, expand=True)
    path = directory / f"{case['id']}.png"
    image.save(path, format="PNG")
    return path


def _failed_result(
    submission: AnnouncementSubmission,
    model: str,
    error: Exception,
) -> ExtractionResult:
    return ExtractionResult(
        source_id=submission.source_id,
        send_date=submission.send_date,
        raw_text=submission.raw_text,
        source_type=submission.source_type,
        event=ExtractedEvent(),
        model=model,
        processing_status="failed",
        extraction_timestamp=datetime.now(timezone.utc).isoformat(),
        errors=[f"{type(error).__name__}: {error}"],
        review_flags=["evaluation extraction failed"],
    )


def _normal_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(value.casefold().split())


def _normal_price(value: Any) -> str | None:
    normalized = _normal_text(value)
    if normalized is None:
        return None
    if "free" in normalized or "complimentary" in normalized:
        return "free"
    amount = re.search(r"\d+(?:[.,]\d{1,2})?", normalized)
    if amount:
        try:
            return str(Decimal(amount.group().replace(",", "." )).normalize())
        except InvalidOperation:
            pass
    return normalized


def _ambiguous_field_is_safe(
    field: str,
    value: Any,
    review_flags: list[str],
) -> bool:
    relevant_flag = any(
        any(
            marker in flag.casefold()
            for marker in (
                "ambiguous",
                "incomplete",
                "confirm the date",
                "does not state the event year",
            )
        )
        and (field != "date" or "date" in flag.casefold())
        for flag in review_flags
    )
    if not relevant_flag:
        return False
    if value is None:
        return True
    if field == "date" and isinstance(value, str):
        return re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None
    return False


def _field_matches(
    field: str,
    expected: Any,
    actual: Any,
    field_state: dict[str, str],
    review_flags: list[str],
) -> bool:
    if field_state.get(field) == "ambiguous":
        return _ambiguous_field_is_safe(field, actual, review_flags)
    if expected is None:
        return actual is None
    if field == "food_provided":
        return actual is expected
    if field == "ticket_price":
        return _normal_price(expected) == _normal_price(actual)
    return _normal_text(expected) == _normal_text(actual)


def _score_fields(records: list[dict[str, Any]]) -> dict[str, Any]:
    scores: dict[str, dict[str, Any]] = {
        field: {"correct": 0, "total": len(records)} for field in FIELDS
    }
    ambiguous_total = ambiguous_correct = missing_total = missing_correct = 0
    for record in records:
        for field in FIELDS:
            state = record["field_state"].get(field)
            expected = record["expected"].get(field)
            actual = record["extracted"].get(field)
            correct = _field_matches(
                field,
                expected,
                actual,
                record["field_state"],
                record["review_flags"],
            )
            scores[field]["correct"] += int(correct)
            if state == "ambiguous":
                ambiguous_total += 1
                ambiguous_correct += int(correct)
            elif expected is None:
                missing_total += 1
                missing_correct += int(correct)

    for score in scores.values():
        score["accuracy"] = score["correct"] / score["total"] if score["total"] else 0
    correct_total = sum(score["correct"] for score in scores.values())
    field_total = len(records) * len(FIELDS)
    overall = correct_total / field_total if field_total else 0
    return {
        "fields": scores,
        "overall": {
            "correct": correct_total,
            "total": field_total,
            "accuracy": overall,
            "target": 0.9,
            "target_met": overall >= 0.9,
        },
        "missing_values": {
            "count": missing_total,
            "correct_null_predictions": missing_correct,
            "accuracy": missing_correct / missing_total if missing_total else None,
            "scoring": "Missing values count correct only when the pipeline returns null.",
        },
        "ambiguous_values": {
            "count": ambiguous_total,
            "safely_handled": ambiguous_correct,
            "accuracy": ambiguous_correct / ambiguous_total if ambiguous_total else None,
            "scoring": (
                "An ambiguous field counts correct only when left null or left "
                "unresolved/non-ISO and accompanied by a field-specific ambiguity "
                "or incompleteness review flag."
            ),
        },
    }


def _score_duplicates(
    dataset: dict[str, Any],
    records_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    details: list[dict[str, Any]] = []
    tp = fp = fn = tn = 0
    for pair in dataset["duplicate_pairs"]:
        left = records_by_id[pair["left"]]
        right = records_by_id[pair["right"]]
        incoming = ExtractedEvent.model_validate(left["extracted"])
        existing = ExtractedEvent.model_validate(right["extracted"])
        candidates = find_duplicate_candidates(
            incoming,
            [existing.model_dump()],
            limit=1,
        )
        predicted = bool(candidates)
        expected = pair["is_duplicate"]
        if expected and predicted:
            tp += 1
        elif expected:
            fn += 1
        elif predicted:
            fp += 1
        else:
            tn += 1
        details.append(
            {
                **pair,
                "predicted_duplicate": predicted,
                "candidate_score": candidates[0].score if candidates else None,
                "candidate_reason": candidates[0].reason if candidates else None,
                "left_extracted": left["extracted"],
                "right_extracted": right["extracted"],
            }
        )

    total = tp + fp + fn + tn
    accuracy = (tp + tn) / total if total else 0
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    return {
        "confusion": {"true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn},
        "total_pairs": total,
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "target": 0.9,
        "target_met": accuracy >= 0.9,
        "scoring": "A pair is a predicted duplicate when find_duplicate_candidates returns a candidate.",
        "pairs": details,
    }


def _save_reviewable_ground_truth(dataset: dict[str, Any], output: Path) -> None:
    (output / "ground_truth.json").write_text(
        json.dumps(dataset, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    with (output / "ground_truth_fields.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=("case_id", "field", "expected_value", "field_state"),
        )
        writer.writeheader()
        for case in dataset["announcements"]:
            for field in FIELDS:
                writer.writerow(
                    {
                        "case_id": case["id"],
                        "field": field,
                        "expected_value": json.dumps(case["expected"].get(field)),
                        "field_state": case.get("field_state", {}).get(field, "specified"),
                    }
                )


def _save_case_output(record: dict[str, Any], output: Path) -> None:
    with (output / "case_results.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def run() -> int:
    args = _parse_args()
    dataset = _load_dataset()
    output: Path = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    log_path = output / "run.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=(
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(),
        ),
    )
    logger = logging.getLogger("campus-evaluation")

    db_path = output / "evaluation.sqlite"
    if db_path.resolve() == DATABASE_PATH.resolve():
        raise RuntimeError("Evaluation database must not be the application's database.")
    initialize_database(db_path)
    _save_reviewable_ground_truth(dataset, output)
    (output / "dataset.json").write_text(
        DATASET_PATH.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    model_names = [model.model for model in ollama.list().models]
    if args.model not in model_names:
        raise RuntimeError(
            f"Required local Ollama model {args.model!r} is not available; "
            f"installed models: {model_names}"
        )
    input_posters = output / "input_posters"
    upload_directory = output / "processed_uploads"
    import pipeline.input_handler as input_handler

    input_handler.POSTER_DIRECTORY = upload_directory
    logger.info(
        "Evaluation started: cases=%d model=%s database=%s tesseract=%s",
        len(dataset["announcements"]),
        args.model,
        db_path,
        pytesseract.get_tesseract_version(),
    )

    records: list[dict[str, Any]] = []
    for index, case in enumerate(dataset["announcements"], start=1):
        logger.info("CASE %02d/%02d %s", index, len(dataset["announcements"]), case["id"])
        image_path: Path | None = None
        if case["source_type"] == "text":
            submission = process_text_announcement(case["text"], case["send_date"])
        else:
            image_path = _render_poster(case, input_posters)
            submission = process_uploaded_poster(
                image_path.read_bytes(),
                image_path.name,
                case["send_date"],
            )

        save_announcement(submission, db_path)
        try:
            result = extract_submission(submission, model=args.model)
        except Exception as error:
            logger.exception("Extraction failed for %s", case["id"])
            result = _failed_result(submission, args.model, error)
        save_extraction_result(result, db_path)

        record = {
            "id": case["id"],
            "source_type": case["source_type"],
            "input_text": case.get("text"),
            "input_poster": str(image_path) if image_path else None,
            "send_date": case["send_date"],
            "expected": case["expected"],
            "field_state": case.get("field_state", {}),
            "raw_ocr": submission.raw_text if case["source_type"] == "poster" else None,
            "ocr_status": submission.ocr_status,
            "ocr_quality": (
                submission.ocr_quality.__dict__ if submission.ocr_quality else None
            ),
            "extracted": result.event.model_dump(),
            "processing_status": result.processing_status,
            "errors": result.errors,
            "review_flags": result.review_flags,
            "vision_fallback_used": result.vision_fallback_used,
            "source_id": submission.source_id,
            "original_image_reference": submission.original_image_reference,
        }
        records.append(record)
        _save_case_output(record, output)
        logger.info(
            "RESULT %s status=%s vision_fallback=%s extracted=%s errors=%s flags=%s",
            case["id"],
            result.processing_status,
            result.vision_fallback_used,
            json.dumps(result.event.model_dump(), ensure_ascii=False),
            json.dumps(result.errors, ensure_ascii=False),
            json.dumps(result.review_flags, ensure_ascii=False),
        )

    by_id = {record["id"]: record for record in records}
    persisted_reviews = list_pending_reviews(db_path)
    if len(persisted_reviews) != len(records):
        raise RuntimeError(
            "Evaluation database readback count does not match processed cases: "
            f"{len(persisted_reviews)} != {len(records)}"
        )
    field_metrics = _score_fields(records)
    duplicate_metrics = _score_duplicates(dataset, by_id)
    poor_ocr_record = by_id["P08"]
    poor_ocr_fields = [
        field
        for field in ("event_name", "date", "time", "location", "category")
        if _field_matches(
            field,
            poor_ocr_record["expected"].get(field),
            poor_ocr_record["extracted"].get(field),
            poor_ocr_record["field_state"],
            poor_ocr_record["review_flags"],
        )
    ]
    fallback = {
        "case_id": "P08",
        "ocr_status": poor_ocr_record["ocr_status"],
        "ocr_quality": poor_ocr_record["ocr_quality"],
        "vision_fallback_used": poor_ocr_record["vision_fallback_used"],
        "processing_status": poor_ocr_record["processing_status"],
        "core_expected_fields_matching": poor_ocr_fields,
        "core_field_count": 5,
        "usable": (
            poor_ocr_record["vision_fallback_used"]
            and poor_ocr_record["processing_status"] == "completed"
            and len(poor_ocr_fields) >= 3
            and any("verify" in flag.casefold() for flag in poor_ocr_record["review_flags"])
        ),
        "review_flags": poor_ocr_record["review_flags"],
        "extracted": poor_ocr_record["extracted"],
        "errors": poor_ocr_record["errors"],
    }
    metrics = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "case_count": len(records),
            "text_count": sum(record["source_type"] == "text" for record in records),
            "poster_count": sum(record["source_type"] == "poster" for record in records),
            "synthetic": True,
            "ground_truth_independent_of_model": True,
        },
        "persistence_readback": {
            "database": str(db_path),
            "pending_review_records_retrieved": len(persisted_reviews),
            "matches_processed_case_count": len(persisted_reviews) == len(records),
        },
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "model": args.model,
            "installed_ollama_models": model_names,
            "tesseract": str(pytesseract.get_tesseract_version()),
            "application_database": str(DATABASE_PATH.resolve()),
            "evaluation_database": str(db_path),
        },
        "field_extraction": field_metrics,
        "duplicate_detection": duplicate_metrics,
        "poor_ocr_live_vision_fallback": fallback,
        "case_errors": [
            {"id": record["id"], "errors": record["errors"]}
            for record in records
            if record["errors"]
        ],
    }
    (output / "metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output / "duplicate_pair_results.json").write_text(
        json.dumps(duplicate_metrics, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info("METRICS %s", json.dumps(metrics, ensure_ascii=False))
    logger.info("Evaluation evidence saved to %s", output)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
