import re
from dataclasses import dataclass
from datetime import date

from pipeline.extraction import ExtractedEvent
from pipeline.standardization import standardize_event


_MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
)
_TEXT_DATE = re.compile(
    rf"\b(?:{_MONTH})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+)\d{{4}}\b",
    re.IGNORECASE,
)
_DAY_TEXT_DATE = re.compile(
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH})\.?,?\s+\d{{4}}\b",
    re.IGNORECASE,
)
_MONTH_WITHOUT_YEAR = re.compile(
    rf"\b(?:{_MONTH})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME = re.compile(
    r"\b(?:[01]?\d|2[0-3]):[0-5]\d\s*(?:a\.?m\.?|p\.?m\.?)?"
    r"|\b(?:1[0-2]|0?[1-9])\s*(?:a\.?m\.?|p\.?m\.?)",
    re.IGNORECASE,
)
_TITLE_WORD = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_TITLE_STOP_WORDS = {
    "a",
    "an",
    "and",
    "at",
    "for",
    "in",
    "of",
    "on",
    "the",
    "to",
}
_FOOD_ITEMS = (
    r"(?:food|pizza|popcorn|snacks?|refreshments?|meals?|lunch|dinner|breakfast|"
    r"coffee|tea|drinks?|beverages?|cookies|donuts)"
)
_FOOD_OFFER = (
    r"(?:will\s+be\s+|is\s+|are\s+|will\s+)?"
    r"(?:provided|served|available|included|offered)"
)
_FOOD_NEGATIVE = re.compile(
    rf"\b(?:no|not|isn't|aren't|won't be|will not be)\b.{{0,35}}\b{_FOOD_ITEMS}\b"
    rf"|\b{_FOOD_ITEMS}\b.{{0,35}}\b(?:not provided|not served|not included|"
    rf"not available|not offered|unavailable|will not be provided|"
    rf"won't be provided|will not be available|won't be available)\b",
    re.IGNORECASE,
)
_FOOD_POSITIVE = re.compile(
    rf"\b{_FOOD_ITEMS}\b.{{0,35}}\b{_FOOD_OFFER}\b"
    rf"|\b{_FOOD_OFFER}\b.{{0,35}}\b{_FOOD_ITEMS}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GroundingResult:
    event: ExtractedEvent
    review_flags: tuple[str, ...]


def _explicit_dates(raw_text: str) -> set[str]:
    dates: set[str] = set()
    for match in _ISO_DATE.finditer(raw_text):
        try:
            dates.add(date.fromisoformat(match.group(0)).isoformat())
        except ValueError:
            continue

    for match in _NUMERIC_DATE.finditer(raw_text):
        first, second = int(match.group(1)), int(match.group(2))
        if first <= 12 and second <= 12 and first != second:
            continue
        standardized = standardize_event(ExtractedEvent(date=match.group(0)))
        if not standardized.review_flags and standardized.event.date:
            dates.add(standardized.event.date)

    for pattern in (_TEXT_DATE, _DAY_TEXT_DATE):
        for match in pattern.finditer(raw_text):
            standardized = standardize_event(ExtractedEvent(date=match.group(0)))
            if not standardized.review_flags and standardized.event.date:
                dates.add(standardized.event.date)
    return dates


def _ambiguous_numeric_date(raw_text: str) -> str | None:
    for match in _NUMERIC_DATE.finditer(raw_text):
        first, second = int(match.group(1)), int(match.group(2))
        if first <= 12 and second <= 12 and first != second:
            return match.group(0)
    return None


def _supported_title(value: str, raw_text: str) -> bool:
    title_words = {
        word.casefold()
        for word in _TITLE_WORD.findall(value)
        if word.casefold() not in _TITLE_STOP_WORDS
    }
    source_words = {word.casefold() for word in _TITLE_WORD.findall(raw_text)}
    return bool(title_words) and title_words <= source_words


def _canonical_time(value: str) -> str | None:
    standardized = standardize_event(ExtractedEvent(time=value))
    if standardized.review_flags:
        return None
    return standardized.event.time


def _supported_time(value: str, raw_text: str) -> bool:
    extracted = _canonical_time(value)
    if extracted is None:
        return value.casefold() in raw_text.casefold()
    return any(_canonical_time(match.group(0)) == extracted for match in _TIME.finditer(raw_text))


def _supported_price(value: str, raw_text: str) -> bool:
    free_price = re.search(
        r"\b(?:free\s+(?:admission|entry|tickets?|event)|"
        r"(?:admission|entry|tickets?|event)\s+(?:is|are)\s+free|"
        r"no\s+(?:charge|cost|fee)\s+(?:for\s+)?(?:admission|entry|tickets?)|"
        r"(?:admission|entry|tickets?)\s+(?:is|are)\s+"
        r"(?:free|complimentary)|complimentary\s+"
        r"(?:admission|entry|tickets?))\b",
        raw_text,
        re.IGNORECASE,
    )
    if re.search(r"\b(?:free|complimentary)\b", value, re.I):
        if re.search(r"\b(?:not|never)\s+(?:free|complimentary)\b", raw_text, re.I):
            return False
        return bool(
            free_price
        )

    amount = re.search(r"\d+(?:[.,]\d{1,2})?", value)
    if amount is None:
        return value.casefold() in raw_text.casefold()
    source_prices = re.findall(
        r"(?:[$]\s*(\d+(?:[.,]\d{1,2})?)|\b(\d+(?:[.,]\d{1,2})?)\s*(?:USD|dollars?))",
        raw_text,
        re.IGNORECASE,
    )
    normalized_amount = amount.group(0).replace(",", ".")
    return any(
        (currency_amount or spoken_amount).replace(",", ".") == normalized_amount
        for currency_amount, spoken_amount in source_prices
    )


def _has_yearless_month_date(raw_text: str) -> bool:
    for match in _MONTH_WITHOUT_YEAR.finditer(raw_text):
        following_text = raw_text[match.end() : match.end() + 16]
        if re.match(r"\s*,?\s*(?:19|20)\d{2}\b", following_text):
            continue
        return True
    return False


def ground_event(event: ExtractedEvent, raw_text: str) -> GroundingResult:
    source = " ".join(raw_text.casefold().split())
    values = event.model_dump()
    flags: list[str] = []

    if values["event_name"] and not _supported_title(values["event_name"], raw_text):
        values["event_name"] = None
        flags.append("AI event name was not fully supported by the announcement.")

    ambiguous_date = _ambiguous_numeric_date(raw_text)
    if ambiguous_date:
        values["date"] = ambiguous_date
        flags.append(
            "The announcement contains an ambiguous numeric date; confirm its "
            "month/day order before acceptance."
        )
    elif values["date"]:
        explicit_dates = _explicit_dates(raw_text)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", values["date"]):
            if values["date"] not in explicit_dates:
                values["date"] = None
                if _has_yearless_month_date(raw_text):
                    flags.append("The announcement does not state the event year; confirm the date.")
                else:
                    flags.append("AI event date was not explicitly supported by the announcement.")
        elif _has_yearless_month_date(raw_text):
            values["date"] = None
            flags.append("The announcement does not state the event year; confirm the date.")
        else:
            values["date"] = None
            flags.append("AI event date was not explicitly supported by the announcement.")

    if values["time"] and not _supported_time(values["time"], raw_text):
        values["time"] = None
        flags.append("AI event time was not explicitly supported by the announcement.")

    if values["location"] and values["location"].casefold() not in source:
        values["location"] = None
        flags.append("AI event location was not explicitly supported by the announcement.")

    if values["category"] and values["category"].casefold() not in source:
        values["category"] = None
        flags.append("AI event category was not explicitly supported by the announcement.")

    if values["ticket_price"] and not _supported_price(values["ticket_price"], raw_text):
        values["ticket_price"] = None
        flags.append("AI ticket price was not explicitly supported by the announcement.")

    if values["food_provided"] is not None:
        unavailable = bool(_FOOD_NEGATIVE.search(raw_text))
        offered = bool(_FOOD_POSITIVE.search(raw_text)) and not unavailable
        if values["food_provided"] is True and not offered:
            values["food_provided"] = None
            flags.append("AI food details were not explicitly supported by the announcement.")
        elif values["food_provided"] is False and not unavailable:
            values["food_provided"] = None
            flags.append("AI food details were not explicitly supported by the announcement.")

    return GroundingResult(
        event=ExtractedEvent.model_validate(values),
        review_flags=tuple(flags),
    )
