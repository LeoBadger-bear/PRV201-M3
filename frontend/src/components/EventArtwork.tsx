import { CalendarDays, Clock3, MapPin } from "lucide-react";
import { displayValue, formatEventDate, formatShortDate, formatTime } from "../lib/format";
import type { CampusEvent } from "../types";

export function EventPoster({
  event,
  variant = "card",
}: {
  event: CampusEvent;
  variant?: "card" | "feature" | "detail";
}) {
  const date = formatShortDate(event.date);
  return (
    <div
      className={`event-poster event-poster--${variant} category-${(event.category ?? "general")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")}`}
    >
      {event.poster_url ? (
        <img alt={`${displayValue(event.event_name)} event poster`} src={event.poster_url} />
      ) : (
        <div className="poster-treatment">
          <span className="poster-treatment__date">
            {date.month} <b>{date.day}</b>
          </span>
          <span className="poster-treatment__rule" />
          <span className="poster-treatment__title">{displayValue(event.event_name)}</span>
          <span className="poster-treatment__category">
            {displayValue(event.category)}
          </span>
        </div>
      )}
      {event.poster_url && (
        <span className="poster-date">
          <b>{date.day}</b>
          <span>{date.month}</span>
        </span>
      )}
    </div>
  );
}

export function EventFacts({ event }: { event: CampusEvent }) {
  return (
    <div className="event-facts">
      <span>
        <CalendarDays aria-hidden="true" size={15} />
        {formatEventDate(event.date)}
      </span>
      <span>
        <Clock3 aria-hidden="true" size={15} />
        {formatTime(event.time)}
      </span>
      <span>
        <MapPin aria-hidden="true" size={15} />
        {displayValue(event.location)}
      </span>
    </div>
  );
}
