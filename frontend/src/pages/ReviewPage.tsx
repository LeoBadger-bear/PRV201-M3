import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  CircleHelp,
  Clock3,
  Copy,
  FileImage,
  FileText,
  RotateCcw,
  ShieldCheck,
  X,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, decideReview, getReview, getReviewQueue, retryExtraction } from "../lib/api";
import { displayValue, formatEventDate, priceLabel } from "../lib/format";
import type { EventFields, ReviewRecord } from "../types";

type EditableEvent = {
  event_name: string;
  date: string;
  time: string;
  location: string;
  category: string;
  ticket_price: string;
  food_provided: "unknown" | "yes" | "no";
};

const initialForm: EditableEvent = {
  event_name: "",
  date: "",
  time: "",
  location: "",
  category: "",
  ticket_price: "",
  food_provided: "unknown",
};

function editable(event: EventFields): EditableEvent {
  return {
    event_name: event.event_name ?? "",
    date: event.date ?? "",
    time: event.time ?? "",
    location: event.location ?? "",
    category: event.category ?? "",
    ticket_price: event.ticket_price ?? "",
    food_provided:
      event.food_provided === true ? "yes" : event.food_provided === false ? "no" : "unknown",
  };
}

function eventPayload(form: EditableEvent): EventFields {
  return {
    event_name: form.event_name.trim() || null,
    date: form.date.trim() || null,
    time: form.time.trim() || null,
    location: form.location.trim() || null,
    category: form.category.trim() || null,
    ticket_price: form.ticket_price.trim() || null,
    food_provided:
      form.food_provided === "unknown" ? null : form.food_provided === "yes",
  };
}

function needsAttention(field: keyof EventFields, flags: string[]): boolean {
  const keywords: Record<keyof EventFields, string[]> = {
    event_name: ["event name", "event_name", "title"],
    date: ["date"],
    time: ["time"],
    location: ["location", "venue"],
    category: ["category"],
    ticket_price: ["ticket price", "price"],
    food_provided: ["food"],
  };
  return flags.some((flag) => {
    const text = flag.toLowerCase();
    return (
      (text.startsWith("missing ") ||
        text.includes("unsupported") ||
        text.includes("unrecognized") ||
        text.includes("ambiguous") ||
        text.includes("invalid") ||
        text.includes("not explicitly supported") ||
        text.includes("not state")) &&
      keywords[field].some((keyword) => text.includes(keyword))
    );
  });
}

function Field({
  label,
  name,
  value,
  onChange,
  attention,
  placeholder,
  type = "text",
  help,
}: {
  label: string;
  name: string;
  value: string;
  onChange: (value: string) => void;
  attention: boolean;
  placeholder?: string;
  type?: string;
  help?: string;
}) {
  return (
    <div className={`review-field${attention ? " review-field--attention" : ""}`}>
      <label htmlFor={name}>
        {label}
        {attention && (
          <span className="attention-label">
            <AlertTriangle aria-hidden="true" size={13} /> Check source
          </span>
        )}
      </label>
      <input
        aria-describedby={help ? `${name}-help` : undefined}
        id={name}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        type={type}
        value={value}
      />
      {help && (
        <small id={`${name}-help`} className="field-hint">
          {help}
        </small>
      )}
    </div>
  );
}

export function ReviewPage() {
  const { sourceId } = useParams();
  const navigate = useNavigate();
  const [record, setRecord] = useState<ReviewRecord | null>(null);
  const [form, setForm] = useState<EditableEvent>(initialForm);
  const [selectedDuplicate, setSelectedDuplicate] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    if (!sourceId) {
      getReviewQueue()
        .then(({ reviews }) => {
          if (!active) return;
          if (reviews.length) {
            navigate(`/review/${encodeURIComponent(reviews[0].source_id)}`, {
              replace: true,
            });
          } else {
            setRecord(null);
            setLoading(false);
          }
        })
        .catch((cause: unknown) => {
          if (active) {
            setError(
              cause instanceof ApiError
                ? cause.message
                : "The review queue could not be loaded.",
            );
            setLoading(false);
          }
        });
    } else {
      getReview(sourceId)
        .then((result) => {
          if (!active) return;
          setRecord(result);
          setForm(editable(result.event));
          setSelectedDuplicate(null);
          setLoading(false);
        })
        .catch((cause: unknown) => {
          if (active) {
            setError(
              cause instanceof ApiError
                ? cause.message
                : "This announcement could not be loaded.",
            );
            setLoading(false);
          }
        });
    }
    return () => {
      active = false;
    };
  }, [sourceId, navigate]);

  const flags = useMemo(
    () => [...(record?.review_flags ?? []), ...(record?.standardization_flags ?? [])],
    [record],
  );
  const event = eventPayload(form);
  const dateIsIso = /^\d{4}-\d{2}-\d{2}$/.test(form.date);
  const canAccept =
    Boolean(form.event_name.trim()) &&
    dateIsIso &&
    !record?.standardization_flags.some((flag) => flag.toLowerCase().includes("invalid"));

  async function submitDecision(
    decision: "accepted" | "duplicate" | "rejected",
  ) {
    if (!record) return;
    setError("");
    if (decision === "accepted" && !canAccept) {
      setError("Add an event name and a complete YYYY-MM-DD event date before accepting.");
      return;
    }
    if (decision === "duplicate" && selectedDuplicate === null) {
      setError("Choose the existing event this announcement duplicates.");
      return;
    }
    setBusy(true);
    try {
      const result = await decideReview(record.source_id, {
        decision,
        ...(decision === "accepted" ? { event } : {}),
        ...(decision === "duplicate"
          ? { duplicate_event_id: selectedDuplicate! }
          : {}),
      });
      if (decision === "accepted" && result.event_id !== null) {
        navigate(`/events/${result.event_id}`);
      } else {
        navigate("/review", { replace: true });
      }
    } catch (cause: unknown) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "The review decision could not be saved.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleRetry() {
    if (!record) return;
    setBusy(true);
    setError("");
    try {
      await retryExtraction(record.source_id);
      const updated = await getReview(record.source_id);
      setRecord(updated);
      setForm(editable(updated.event));
    } catch (cause: unknown) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Extraction could not be retried. Check the local model service.",
      );
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="page-wrap">
        <div aria-label="Loading review" className="skeleton skeleton--review" />
      </div>
    );
  }
  if (error && !record) {
    return (
      <div className="page-wrap">
        <div className="page-error" role="alert">
          <p>{error}</p>
          <Link className="text-link" to="/">
            Return to events
          </Link>
        </div>
      </div>
    );
  }
  if (!record) {
    return (
      <div className="page-wrap review-empty">
        <Link className="back-link" to="/">
          <ArrowLeft aria-hidden="true" size={16} /> Back to events
        </Link>
        <section className="discovery-empty">
          <span className="empty-mark" aria-hidden="true">
            <ShieldCheck size={23} />
          </span>
          <div>
            <p className="eyebrow eyebrow--green">REVIEW WORKSPACE</p>
            <h1>All caught up.</h1>
            <p>There are no announcements waiting for review.</p>
            <Link className="button button--primary" to="/submit">
              Add an announcement
            </Link>
          </div>
        </section>
      </div>
    );
  }

  const foodValue = form.food_provided;
  return (
    <div className="review-workspace">
      <header className="review-workspace__header">
        <div className="review-workspace__heading">
          <Link className="back-link" to="/review">
            <ArrowLeft aria-hidden="true" size={16} />
            Review queue
          </Link>
          <div>
            <p className="eyebrow eyebrow--green">HUMAN REVIEW</p>
            <h1>Check the source. Confirm the details.</h1>
            <p className="page-deck">
              Nothing reaches the campus calendar until a person accepts it.
            </p>
          </div>
        </div>
        <div className="review-source-kind">
          {record.source_type === "image" ? (
            <FileImage aria-hidden="true" size={16} />
          ) : (
            <FileText aria-hidden="true" size={16} />
          )}
          {record.source_type === "image" ? "Poster source" : "Text source"}
        </div>
      </header>

      <div className="review-columns">
        <section aria-labelledby="source-heading" className="source-pane">
          <div className="pane-heading">
            <div>
              <p className="eyebrow">ORIGINAL SOURCE</p>
              <h2 id="source-heading">Announcement</h2>
            </div>
            <span className="source-date">{formatEventDate(record.send_date)}</span>
          </div>
          {record.poster_url ? (
            <div className="source-poster-frame">
              <img
                alt={record.original_filename || "Original event poster"}
                src={record.poster_url}
              />
            </div>
          ) : (
            <div className="source-document">
              <div className="source-document__top">
                <FileText aria-hidden="true" size={16} />
                <span>Original announcement text</span>
              </div>
              <p>{record.raw_text || "No source text was saved."}</p>
            </div>
          )}
          {record.source_type === "image" && (
            <details className="ocr-details">
              <summary>View OCR text</summary>
              <p>{record.raw_text || "No text could be read from this poster."}</p>
            </details>
          )}
          {record.ocr_status === "low_quality" && (
            <div className="source-warning">
              <AlertTriangle aria-hidden="true" size={16} />
              <div>
                <strong>OCR needs a visual check</strong>
                <p>Compare every extracted value directly with the poster.</p>
              </div>
            </div>
          )}
          {record.review_flags.length > 0 && (
            <div className="review-flags">
              {record.review_flags.map((flag) => (
                <p key={flag}>
                  <CircleHelp aria-hidden="true" size={14} />
                  {flag}
                </p>
              ))}
            </div>
          )}
        </section>

        <section aria-labelledby="fields-heading" className="fields-pane">
          <div className="pane-heading">
            <div>
              <p className="eyebrow">EXTRACTED DRAFT</p>
              <h2 id="fields-heading">Event details</h2>
            </div>
            {record.processing_status === "completed" ? (
              <span className="status-label status-label--ready">
                <CheckCircle2 aria-hidden="true" size={15} /> Ready to review
              </span>
            ) : (
              <span className="status-label status-label--error">
                <AlertTriangle aria-hidden="true" size={15} /> Extraction failed
              </span>
            )}
          </div>

          {record.errors.map((item) => (
            <div className="inline-alert inline-alert--error" key={item} role="alert">
              {item}
            </div>
          ))}
          {record.processing_status === "failed" && (
            <button
              className="button button--outline retry-button"
              disabled={busy}
              onClick={handleRetry}
              type="button"
            >
              <RotateCcw aria-hidden="true" size={16} />
              Retry local extraction
            </button>
          )}

          <div className="review-fields">
            <Field
              attention={needsAttention("event_name", flags)}
              label="Event name"
              name="event-name"
              onChange={(value) => setForm((current) => ({ ...current, event_name: value }))}
              placeholder="Event name"
              value={form.event_name}
            />
            <div className="review-fields__pair">
              <Field
                attention={needsAttention("date", flags)}
                help="Use YYYY-MM-DD to resolve an ambiguous date."
                label="Date"
                name="event-date"
                onChange={(value) => setForm((current) => ({ ...current, date: value }))}
                placeholder="YYYY-MM-DD"
                value={form.date}
              />
              <Field
                attention={needsAttention("time", flags)}
                help="Keep AM/PM when shown in the source."
                label="Time"
                name="event-time"
                onChange={(value) => setForm((current) => ({ ...current, time: value }))}
                placeholder="Not listed"
                value={form.time}
              />
            </div>
            <Field
              attention={needsAttention("location", flags)}
              label="Location"
              name="event-location"
              onChange={(value) => setForm((current) => ({ ...current, location: value }))}
              placeholder="Not listed"
              value={form.location}
            />
            <div className="review-fields__pair">
              <Field
                attention={needsAttention("category", flags)}
                label="Category"
                name="event-category"
                onChange={(value) => setForm((current) => ({ ...current, category: value }))}
                placeholder="Not listed"
                value={form.category}
              />
              <Field
                attention={needsAttention("ticket_price", flags)}
                label="Admission"
                name="event-price"
                onChange={(value) => setForm((current) => ({ ...current, ticket_price: value }))}
                placeholder="Not listed"
                value={form.ticket_price}
              />
            </div>
            <div
              className={`review-field${needsAttention("food_provided", flags) ? " review-field--attention" : ""}`}
            >
              <label htmlFor="food-provided">
                Food availability
                {needsAttention("food_provided", flags) && (
                  <span className="attention-label">
                    <AlertTriangle aria-hidden="true" size={13} /> Check source
                  </span>
                )}
              </label>
              <select
                id="food-provided"
                onChange={(change) =>
                  setForm((current) => ({
                    ...current,
                    food_provided: change.target.value as EditableEvent["food_provided"],
                  }))
                }
                value={foodValue}
              >
                <option value="unknown">Not stated</option>
                <option value="yes">Food is provided</option>
                <option value="no">Food is not provided</option>
              </select>
            </div>
          </div>

          {record.duplicate_candidates.length > 0 && (
            <section aria-label="Possible duplicate events" className="duplicate-panel">
              <div className="duplicate-panel__heading">
                <AlertTriangle aria-hidden="true" size={17} />
                <div>
                  <strong>Possible duplicate</strong>
                  <p>Compare the details before accepting this announcement.</p>
                </div>
              </div>
              <div className="duplicate-candidates">
                {record.duplicate_candidates.map((candidate) => (
                  <label
                    className={`duplicate-candidate${selectedDuplicate === candidate.event.id ? " is-selected" : ""}`}
                    key={candidate.event.id}
                  >
                    <input
                      checked={selectedDuplicate === candidate.event.id}
                      name="duplicate-event"
                      onChange={() => setSelectedDuplicate(candidate.event.id)}
                      type="radio"
                    />
                    <span className="duplicate-candidate__content">
                      <strong>{displayValue(candidate.event.event_name)}</strong>
                      <span>
                        {formatEventDate(candidate.event.date)} ·{" "}
                        {displayValue(candidate.event.location)}
                      </span>
                      <small>{candidate.reason}</small>
                    </span>
                    <span className="duplicate-candidate__score">
                      {Math.round(candidate.score)}%
                    </span>
                  </label>
                ))}
              </div>
            </section>
          )}

          {record.standardization_flags.map((flag) => (
            <div className="inline-alert inline-alert--warning" key={flag} role="status">
              {flag}
            </div>
          ))}
          {error && (
            <div className="inline-alert inline-alert--error" role="alert">
              {error}
            </div>
          )}
          <div className="review-actions">
            <button
              className="button button--quiet"
              disabled={busy}
              onClick={() => submitDecision("rejected")}
              type="button"
            >
              <X aria-hidden="true" size={16} /> Reject
            </button>
            <button
              className="button button--outline"
              disabled={busy || selectedDuplicate === null}
              onClick={() => submitDecision("duplicate")}
              type="button"
            >
              <Copy aria-hidden="true" size={15} /> Mark duplicate
            </button>
            <button
              className="button button--primary"
              disabled={busy || !canAccept}
              onClick={() => submitDecision("accepted")}
              type="button"
            >
              {busy ? (
                <span className="button-spinner" aria-hidden="true" />
              ) : (
                <Check aria-hidden="true" size={16} />
              )}
              Accept event
            </button>
          </div>
          <p className="review-safeguard">
            <ShieldCheck aria-hidden="true" size={15} />
            Only confirmed details are saved to the event calendar.
          </p>
        </section>
      </div>
      <div className="review-mobile-back">
        <Link to="/">
          <ArrowLeft aria-hidden="true" size={15} /> Return to events
        </Link>
        <span>
          <Clock3 aria-hidden="true" size={14} />
          Announced {formatEventDate(record.send_date)}
        </span>
      </div>
    </div>
  );
}
