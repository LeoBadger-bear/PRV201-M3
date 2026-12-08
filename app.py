import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

from pipeline.duplicates import DuplicateCandidate, find_duplicate_candidates
from pipeline.extraction import (
    DEFAULT_MODEL,
    ExtractedEvent,
    ExtractionResult,
    OllamaUnavailableError,
)
from pipeline.input_handler import (
    AnnouncementSubmission,
    InputValidationError,
    process_text_announcement,
    process_uploaded_poster,
)
from pipeline.standardization import standardize_event
from pipeline.workflow import extract_submission
from storage.database import (
    DATABASE_PATH,
    ReviewStateError,
    get_review_record,
    initialize_database,
    list_events,
    list_pending_reviews,
    retry_extraction_result,
    save_announcement,
    save_extraction_result,
    save_review_decision,
)


st.set_page_config(
    page_title="Campus Event Organizer",
    page_icon="📅",
    layout="wide",
)

try:
    initialize_database()
except sqlite3.Error as error:
    st.error(f"Could not initialize the event database: {error}")
    st.stop()

st.title("Campus Event Organizer")
st.caption(
    "Extract event details locally with Gemma 3 4B and Tesseract, then review "
    "the source and confirm every event before saving it."
)
st.caption(f"Database: {DATABASE_PATH}")

capture_tab, review_tab, events_tab = st.tabs(
    ["New announcement", "Review & confirm", "Saved events"]
)


def _extract_and_save(
    submission: AnnouncementSubmission,
    retry: bool = False,
) -> bool:
    try:
        result = extract_submission(submission, model=DEFAULT_MODEL)
    except OllamaUnavailableError as error:
        result = ExtractionResult(
            source_id=submission.source_id,
            send_date=submission.send_date,
            raw_text=submission.raw_text,
            source_type=submission.source_type,
            event=ExtractedEvent(),
            model=DEFAULT_MODEL,
            processing_status="failed",
            extraction_timestamp=datetime.now(timezone.utc).isoformat(),
            errors=[str(error)],
            review_flags=["Retry extraction after confirming local Ollama is available."],
        )
        if retry:
            retry_extraction_result(result)
        else:
            save_extraction_result(result)
        st.session_state["active_source_id"] = submission.source_id
        st.session_state.pop("pending_submission", None)
        st.error(str(error))
        return False

    if retry:
        retry_extraction_result(result)
    else:
        save_extraction_result(result)
    st.session_state["active_source_id"] = submission.source_id
    st.session_state.pop("pending_submission", None)
    st.success("Extraction is ready for human review; it has not been accepted yet.")
    return True


with capture_tab:
    st.subheader("Add an announcement")
    source_type = st.radio(
        "Input type",
        ["Text announcement", "Poster image"],
        horizontal=True,
        key="input_type",
    )

    with st.form("announcement_form"):
        announcement_date = st.date_input(
            "Original announcement date",
            value=date.today(),
        )
        announcement_text = ""
        uploaded_file = None
        if source_type == "Text announcement":
            announcement_text = st.text_area(
                "Announcement text",
                placeholder="Paste the complete campus event announcement...",
                height=200,
            )
        else:
            uploaded_file = st.file_uploader(
                "Poster image",
                type=["jpg", "jpeg", "png"],
                help="JPG, JPEG, or PNG; maximum 10 MB.",
            )
        process_clicked = st.form_submit_button(
            "Process announcement",
            type="primary",
        )

    if process_clicked:
        try:
            if source_type == "Text announcement":
                submission = process_text_announcement(
                    announcement_text,
                    announcement_date.isoformat(),
                )
            else:
                if uploaded_file is None:
                    raise InputValidationError("Choose a poster image to process.")
                submission = process_uploaded_poster(
                    uploaded_file.getvalue(),
                    uploaded_file.name,
                    announcement_date.isoformat(),
                )
            save_announcement(submission)
            st.session_state["pending_submission"] = submission
            _extract_and_save(submission)
        except (InputValidationError, RuntimeError) as error:
            st.error(str(error))
        except sqlite3.Error as error:
            st.error(f"Could not save this announcement: {error}")

    pending_submission = st.session_state.get("pending_submission")
    if pending_submission is not None:
        st.warning(
            "The announcement was saved, but extraction did not complete. "
            "Check Ollama and retry; it remains available for review."
        )
        if st.button("Retry local extraction", key="retry_extraction"):
            try:
                _extract_and_save(pending_submission)
            except OllamaUnavailableError as error:
                st.error(str(error))
            except sqlite3.Error as error:
                st.error(f"Could not save the extraction result: {error}")


with review_tab:
    st.subheader("Review extracted event details")
    try:
        pending_reviews = list_pending_reviews()
    except sqlite3.Error as error:
        st.error(f"Could not load the review queue: {error}")
        pending_reviews = []

    if not pending_reviews:
        st.info("There are no announcements awaiting review.")
    else:
        active_id = st.session_state.get("active_source_id")
        source_ids = [str(record["source_id"]) for record in pending_reviews]
        selected_index = source_ids.index(active_id) if active_id in source_ids else 0
        selected_source_id = st.selectbox(
            "Announcement to review",
            source_ids,
            index=selected_index,
            format_func=lambda source_id: next(
                (
                    f"{record['event_name'] or 'Untitled event'} — "
                    f"{record['send_date']} ({source_id[:8]})"
                    for record in pending_reviews
                    if record["source_id"] == source_id
                ),
                source_id,
            ),
        )

        try:
            record = get_review_record(selected_source_id)
        except sqlite3.Error as error:
            st.error(f"Could not load this announcement: {error}")
            record = None

        if record:
            st.write(
                f"**Source:** {record['source_type']} · "
                f"announced {record['send_date']} · "
                f"extraction {record['processing_status']}"
            )
            if record["original_image_reference"]:
                image_path = Path(str(record["original_image_reference"]))
                if image_path.is_file():
                    st.image(
                        str(image_path),
                        caption=str(record["original_filename"] or "Poster"),
                        width="stretch",
                    )
            if record["ocr_status"]:
                st.write(f"**OCR status:** {record['ocr_status']}")
            for warning in record["ocr_warnings"]:
                st.warning(str(warning))
            st.text_area(
                "Original announcement / OCR text",
                value=str(record["raw_text"]),
                height=180,
                disabled=True,
                key=f"original_{selected_source_id}",
            )
            for error in record["errors"]:
                st.error(str(error))
            for flag in record["review_flags"]:
                st.warning(str(flag))

            if record["processing_status"] == "failed":
                if st.button(
                    "Retry extraction with Gemma",
                    key=f"retry_review_{selected_source_id}",
                ):
                    submission = AnnouncementSubmission(
                        source_id=str(record["source_id"]),
                        source_type=str(record["source_type"]),
                        send_date=str(record["send_date"]),
                        raw_text=str(record["raw_text"]),
                        original_filename=record["original_filename"],
                        original_image_reference=record["original_image_reference"],
                        ocr_status=record["ocr_status"],
                        ocr_quality=None,
                        processing_timestamp=str(record["announcement_timestamp"]),
                    )
                    try:
                        if _extract_and_save(submission, retry=True):
                            st.rerun()
                    except (ReviewStateError, sqlite3.Error) as error:
                        st.error(str(error))

            food_options = ["Unspecified", "Yes", "No"]
            original_food = record["food_provided"]
            food_default = (
                "Yes" if original_food == "true"
                else "No" if original_food == "false"
                else "Unspecified"
            )
            event = ExtractedEvent(
                event_name=st.text_input(
                    "Event name",
                    value=str(record["event_name"] or ""),
                    key=f"review_name_{selected_source_id}",
                )
                or None,
                date=st.text_input(
                    "Event date",
                    value=str(record["event_date"] or ""),
                    help="Use a complete, unambiguous date (for example 2026-12-05).",
                    key=f"review_date_{selected_source_id}",
                )
                or None,
                time=st.text_input(
                    "Event time",
                    value=str(record["event_time"] or ""),
                    help="Include AM/PM when the time could otherwise be ambiguous.",
                    key=f"review_time_{selected_source_id}",
                )
                or None,
                location=st.text_input(
                    "Location",
                    value=str(record["location"] or ""),
                    key=f"review_location_{selected_source_id}",
                )
                or None,
                category=st.text_input(
                    "Category",
                    value=str(record["category"] or ""),
                    key=f"review_category_{selected_source_id}",
                )
                or None,
                ticket_price=st.text_input(
                    "Ticket price",
                    value=str(record["ticket_price"] or ""),
                    key=f"review_price_{selected_source_id}",
                )
                or None,
                food_provided=(
                    None
                    if st.selectbox(
                        "Food provided",
                        food_options,
                        index=food_options.index(food_default),
                        key=f"review_food_{selected_source_id}",
                    )
                    == "Unspecified"
                    else st.session_state[f"review_food_{selected_source_id}"] == "Yes"
                ),
            )

            standardized = standardize_event(event)
            if standardized.review_flags:
                for flag in standardized.review_flags:
                    st.warning(flag)

            try:
                duplicate_check_ok = True
                candidates = find_duplicate_candidates(
                    standardized.event,
                    list_events(),
                )
            except sqlite3.Error as error:
                st.error(f"Could not check for possible duplicates: {error}")
                candidates = []
                duplicate_check_ok = False

            selected_candidate: DuplicateCandidate | None = None
            if candidates:
                st.warning(
                    "Possible duplicate(s) found. Compare dates, location, and time "
                    "before deciding."
                )
                st.dataframe(
                    [
                        {
                            "Score": candidate.score,
                            "Event": candidate.event.get("event_name"),
                            "Date": candidate.event.get("date"),
                            "Time": candidate.event.get("time"),
                            "Location": candidate.event.get("location"),
                            "Reason": candidate.reason,
                        }
                        for candidate in candidates
                    ],
                    hide_index=True,
                    width="stretch",
                )
                selected_candidate = st.selectbox(
                    "Existing event to compare",
                    candidates,
                    format_func=lambda candidate: (
                        f"{candidate.event.get('event_name')} — "
                        f"{candidate.event.get('date')} · "
                        f"{candidate.event.get('location') or 'Location not listed'}"
                    ),
                    key=f"duplicate_{selected_source_id}",
                )

            accept_col, duplicate_col, reject_col = st.columns(3)
            if accept_col.button(
                "Accept as a new event",
                type="primary",
                disabled=not duplicate_check_ok,
                key=f"accept_{selected_source_id}",
            ):
                try:
                    event_id = save_review_decision(
                        selected_source_id,
                        "accepted",
                        event=standardized.event,
                    )
                    st.success(f"Event accepted and saved (record {event_id}).")
                    st.rerun()
                except (ValueError, ReviewStateError, sqlite3.Error) as error:
                    st.error(str(error))
            if duplicate_col.button(
                "Confirm as duplicate",
                disabled=selected_candidate is None,
                key=f"mark_duplicate_{selected_source_id}",
            ):
                try:
                    save_review_decision(
                        selected_source_id,
                        "duplicate",
                        duplicate_event_id=(
                            int(selected_candidate.event["id"])
                            if selected_candidate
                            else None
                        ),
                    )
                    st.success("Announcement marked as a duplicate of the selected event.")
                    st.rerun()
                except (ValueError, ReviewStateError, sqlite3.Error) as error:
                    st.error(str(error))
            if reject_col.button(
                "Reject announcement",
                key=f"reject_{selected_source_id}",
            ):
                try:
                    save_review_decision(selected_source_id, "rejected")
                    st.success("Announcement rejected; no event was saved.")
                    st.rerun()
                except (ValueError, ReviewStateError, sqlite3.Error) as error:
                    st.error(str(error))


with events_tab:
    st.subheader("Search accepted events")
    try:
        all_events = list_events()
    except sqlite3.Error as error:
        st.error(f"Could not load event filters: {error}")
        all_events = []
    categories = sorted(
        {
            str(event["category"])
            for event in all_events
            if event["category"]
        }
    )
    search_col, category_col = st.columns(2)
    search_term = search_col.text_input("Search name, location, or category")
    selected_category = category_col.selectbox(
        "Category",
        ["All categories", *categories],
    )
    date_col_1, date_col_2 = st.columns(2)
    start_date = date_col_1.date_input("From event date", value=None)
    end_date = date_col_2.date_input("Through event date", value=None)

    try:
        events = list_events(
            search=search_term,
            category=None if selected_category == "All categories" else selected_category,
            start_date=start_date.isoformat() if start_date else None,
            end_date=end_date.isoformat() if end_date else None,
        )
    except sqlite3.Error as error:
        st.error(f"Could not search saved events: {error}")
        events = []

    if events:
        st.dataframe(
            pd.DataFrame(events).drop(
                columns=["id", "source_id", "send_date", "review_flags"],
                errors="ignore",
            ),
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("No accepted events match these filters.")
