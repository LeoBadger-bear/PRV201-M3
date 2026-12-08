from evaluation.run_evaluation import _field_matches


def test_yearless_ambiguous_date_can_be_safely_left_unresolved() -> None:
    assert _field_matches(
        "date",
        None,
        None,
        {"date": "ambiguous"},
        ["The announcement does not state the event year; confirm the date."],
    )


def test_ambiguous_date_is_not_safe_when_normalized_without_evidence() -> None:
    assert not _field_matches(
        "date",
        None,
        "2027-03-10",
        {"date": "ambiguous"},
        ["The announcement does not state the event year; confirm the date."],
    )


def test_missing_expected_value_requires_null_extraction() -> None:
    assert _field_matches("ticket_price", None, None, {}, [])
    assert not _field_matches("ticket_price", None, "Free", {}, [])
