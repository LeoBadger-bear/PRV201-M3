from dataclasses import dataclass
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter


@dataclass(frozen=True)
class PreprocessedImage:
    name: str
    image: Image.Image


def open_poster_image(file_bytes: bytes) -> Image.Image:
    try:
        image = Image.open(BytesIO(file_bytes))
        image.verify()
        image = Image.open(BytesIO(file_bytes))
        image.load()
        return image
    except Exception as error:
        raise ValueError("The uploaded poster could not be opened as an image.") from error


def preprocess_for_ocr(image: Image.Image) -> list[PreprocessedImage]:
    rgb = image.convert("RGB")
    candidates = [PreprocessedImage("original", rgb.copy())]

    grayscale = rgb.convert("L")
    enhanced = ImageEnhance.Contrast(grayscale).enhance(2.0)
    candidates.append(PreprocessedImage("grayscale_contrast", enhanced))

    denoised = enhanced.filter(ImageFilter.MedianFilter(size=3))
    candidates.append(PreprocessedImage("denoised", denoised))

    array = np.asarray(denoised)
    adaptive = cv2.adaptiveThreshold(
        array,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )
    candidates.append(
        PreprocessedImage("adaptive_threshold", Image.fromarray(adaptive).convert("L"))
    )
    return candidates
