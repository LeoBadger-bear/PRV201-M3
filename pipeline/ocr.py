import re
from dataclasses import dataclass
from statistics import mean
from typing import Callable

import pytesseract
from PIL import Image
from pytesseract import Output


OCRFunction = Callable[[Image.Image], str]
OCRConfidenceFunction = Callable[[Image.Image], float | None]
OCROrientationFunction = Callable[[Image.Image], int | None]


@dataclass(frozen=True)
class OCRQualityResult:
    readable_chars: int
    word_count: int
    garbled_ratio: float
    warnings: tuple[str, ...]
    average_confidence: float | None = None
    orientation_rotation: int | None = None


@dataclass(frozen=True)
class OCRResult:
    raw_text: str
    status: str
    quality: OCRQualityResult
    selected_variant: str


def assess_ocr_quality(
    text: str,
    average_confidence: float | None = None,
    orientation_rotation: int | None = None,
) -> OCRQualityResult:
    cleaned = text.strip()
    readable = re.findall(r"[A-Za-z0-9]", cleaned)
    words = re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*", cleaned)
    tokens = re.findall(r"\S+", cleaned)

    if not readable:
        garbled_ratio = 1.0
        warnings = ("No readable text was extracted.",)
    else:
        unusual = re.findall(r"[^A-Za-z0-9\s.,!?;:'\"()\-/$&]", cleaned)
        garbled_ratio = len(unusual) / max(len(cleaned), 1)
        warnings = []
        if len(readable) < 20 or len(words) < 3:
            warnings.append("Very little readable text was extracted.")
        if garbled_ratio >= 0.15:
            warnings.append("The OCR output contains excessive garbled characters.")
        if average_confidence is not None and average_confidence < 30:
            warnings.append(
                f"OCR confidence is low ({average_confidence:.1f}%)."
            )
        if orientation_rotation in (90, 180, 270):
            warnings.append(
                "Tesseract detected rotated text; verify the OCR against the poster."
            )

    return OCRQualityResult(
        readable_chars=len(readable),
        word_count=len(words),
        garbled_ratio=round(garbled_ratio, 4),
        warnings=tuple(warnings),
        average_confidence=(
            round(average_confidence, 2)
            if average_confidence is not None
            else None
        ),
        orientation_rotation=orientation_rotation,
    )


def _tesseract_confidence(image: Image.Image) -> float | None:
    data = pytesseract.image_to_data(image, output_type=Output.DICT)
    confidence_values = [
        float(value)
        for value in data["conf"]
        if value != "-1" and float(value) >= 0
    ]
    return mean(confidence_values) if confidence_values else None


def _tesseract_orientation_rotation(image: Image.Image) -> int | None:
    try:
        orientation = pytesseract.image_to_osd(image, output_type=Output.DICT)
    except pytesseract.TesseractError:
        return None
    rotation = int(orientation["rotate"])
    return rotation if rotation in (0, 90, 180, 270) else None


def _candidate_score(
    text: str,
    average_confidence: float | None,
    orientation_rotation: int | None,
) -> float:
    quality = assess_ocr_quality(text, average_confidence, orientation_rotation)
    word_score = min(quality.word_count, 100) / 100
    readable_score = min(quality.readable_chars, 1000) / 1000
    penalty = quality.garbled_ratio * 2
    warning_penalty = len(quality.warnings) * 0.35
    confidence_score = (average_confidence or 0) / 100
    return (
        0.45 * word_score
        + 0.35 * readable_score
        + 0.2 * confidence_score
        - penalty
        - warning_penalty
    )


def extract_text_from_variants(
    variants: list[tuple[str, Image.Image]],
    ocr_function: OCRFunction | None = None,
    confidence_function: OCRConfidenceFunction | None = None,
    orientation_function: OCROrientationFunction | None = None,
) -> OCRResult:
    if not variants:
        raise RuntimeError("No image variants were available for OCR.")

    measure_confidence = ocr_function is None
    selected_ocr_function = ocr_function or pytesseract.image_to_string
    selected_confidence_function = confidence_function
    if measure_confidence and selected_confidence_function is None:
        selected_confidence_function = _tesseract_confidence
    selected_orientation_function = orientation_function
    if measure_confidence and selected_orientation_function is None:
        selected_orientation_function = _tesseract_orientation_rotation

    selections: list[tuple[float, str, str, float | None, int | None]] = []
    for name, image in variants:
        text = selected_ocr_function(image).strip()
        confidence = (
            selected_confidence_function(image)
            if selected_confidence_function is not None
            else None
        )
        rotation = (
            selected_orientation_function(image)
            if selected_orientation_function is not None
            else None
        )
        score = _candidate_score(text, confidence, rotation)
        selections.append((score, name, text, confidence, rotation))

    score, selected_variant, raw_text, confidence, rotation = max(
        selections, key=lambda item: item[0]
    )
    quality = assess_ocr_quality(raw_text, confidence, rotation)

    if quality.warnings:
        status = "low_quality"
    else:
        status = "completed"

    return OCRResult(
        raw_text=raw_text,
        status=status,
        quality=quality,
        selected_variant=selected_variant,
    )
