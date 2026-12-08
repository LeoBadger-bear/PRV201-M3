import io

import pytest
from PIL import Image

from pipeline.input_handler import (
    InputValidationError,
    process_text_announcement,
    process_uploaded_poster,
)


def test_text_announcement_requires_a_real_iso_send_date() -> None:
    with pytest.raises(InputValidationError, match="valid calendar date"):
        process_text_announcement("Club meeting", "2026-02-30")

    with pytest.raises(InputValidationError, match="YYYY-MM-DD"):
        process_text_announcement("Club meeting", "20261201")


def test_poster_date_is_validated_before_ocr_or_file_persistence(
    tmp_path,
    monkeypatch,
) -> None:
    poster_directory = tmp_path / "posters"
    monkeypatch.setattr(
        "pipeline.input_handler.POSTER_DIRECTORY",
        poster_directory,
    )
    image = Image.new("RGB", (20, 20), "white")
    output = io.BytesIO()
    image.save(output, format="PNG")

    with pytest.raises(InputValidationError, match="valid calendar date"):
        process_uploaded_poster(
            output.getvalue(),
            "poster.png",
            "not-a-date",
            ocr_function=lambda _image: "should not run",
        )

    assert not poster_directory.exists()
