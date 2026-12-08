import { useEffect, useState } from "react";
import {
  ArrowLeft,
  CalendarDays,
  Clock3,
  MapPin,
  Utensils,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { EventPoster } from "../components/EventArtwork";
import { ApiError, getEvent } from "../lib/api";
import { displayValue, foodLabel, formatEventDate, formatTime, priceLabel } from "../lib/format";
import type { CampusEvent } from "../types";

export function EventDetailPage() {
  const { eventId = "" } = useParams();
  const navigate = useNavigate();
  const [event, setEvent] = useState<CampusEvent | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getEvent(eventId)
      .then((result) => {
        if (active) setEvent(result);
      })
      .catch((cause: unknown) => {
        if (active) {
          setError(
            cause instanceof ApiError
              ? cause.message
              : "This event could not be loaded.",
          );
        }
      });
    return () => {
      active = false;
    };
  }, [eventId]);

  if (error) {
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
  if (!event) {
    return (
      <div aria-label="Loading event" className="page-wrap">
        <div className="skeleton skeleton--detail" />
      </div>
    );
  }

  return (
    <div className="page-wrap event-detail-page">
      <button className="back-link" onClick={() => navigate(-1)} type="button">
        <ArrowLeft aria-hidden="true" size={16} />
        Back to events
      </button>
      <article className="event-detail">
        <div className="event-detail__art">
          <EventPoster event={event} variant="detail" />
        </div>
        <div className="event-detail__content">
          <p className="eyebrow eyebrow--green">
            {displayValue(event.category).toUpperCase()}
          </p>
          <h1>{displayValue(event.event_name)}</h1>
          <p className="event-detail__summary">
            Shared by your campus community. Confirm event details with the source
            announcement if anything needs clarification.
          </p>
          <div className="event-detail__quickfacts">
            <div>
              <CalendarDays aria-hidden="true" size={18} />
              <span>{formatEventDate(event.date)}</span>
            </div>
            <div>
              <Clock3 aria-hidden="true" size={18} />
              <span>{formatTime(event.time)}</span>
            </div>
            <div>
              <MapPin aria-hidden="true" size={18} />
              <span>{displayValue(event.location)}</span>
            </div>
          </div>
          <div className="detail-divider" />
          <div className="detail-value-row">
            <span>Admission</span>
            <strong>{priceLabel(event.ticket_price)}</strong>
          </div>
          <div className="detail-value-row">
            <span>
              <Utensils aria-hidden="true" size={15} />
              Food
            </span>
            <strong>{foodLabel(event.food_provided)}</strong>
          </div>
          <div className="detail-source">
            <span className="eyebrow">SOURCE</span>
            <p>
              {event.source_type === "image" ? "Poster announcement" : "Text announcement"}
              {event.send_date ? ` · received ${formatEventDate(event.send_date)}` : ""}
            </p>
            {event.raw_text && (
              <details>
                <summary>View original announcement</summary>
                <p className="original-announcement">{event.raw_text}</p>
              </details>
            )}
          </div>
          <Link className="button button--outline event-detail__back" to="/">
            Explore more events
          </Link>
        </div>
      </article>
    </div>
  );
}
