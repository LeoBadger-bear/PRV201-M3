import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  Search,
  SlidersHorizontal,
  MapPin,
  CalendarDays,
} from "lucide-react";
import { Link } from "react-router-dom";
import { EventFacts, EventPoster } from "../components/EventArtwork";
import { ApiError, getCategories, getEvents } from "../lib/api";
import { displayValue, formatEventDate, priceLabel } from "../lib/format";
import type { CampusEvent } from "../types";

type DateRange = "all" | "week" | "month";

function localDate(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function eventDateRange(range: DateRange): { start_date?: string; end_date?: string } {
  if (range === "all") return {};
  const now = new Date();
  const end = new Date(now);
  end.setDate(now.getDate() + (range === "week" ? 7 : 31));
  return { start_date: localDate(now), end_date: localDate(end) };
}

function FeaturedEvent({ event }: { event: CampusEvent }) {
  return (
    <Link className="featured-event" to={`/events/${event.id}`}>
      <EventPoster event={event} variant="feature" />
      <div className="featured-event__body">
        <div className="event-meta">
          <span>{displayValue(event.category)}</span>
          <span>{priceLabel(event.ticket_price)}</span>
        </div>
        <h2>{displayValue(event.event_name)}</h2>
        <EventFacts event={event} />
        <span className="text-link">
          Event details <ArrowRight aria-hidden="true" size={16} />
        </span>
      </div>
    </Link>
  );
}

function CompactEvent({ event }: { event: CampusEvent }) {
  return (
    <Link className="compact-event" to={`/events/${event.id}`}>
      <EventPoster event={event} />
      <span className="compact-event__copy">
        <span className="eyebrow">{displayValue(event.category)}</span>
        <strong>{displayValue(event.event_name)}</strong>
        <span>{formatEventDate(event.date)}</span>
        <span className="compact-event__location">
          <MapPin aria-hidden="true" size={13} />
          {displayValue(event.location)}
        </span>
      </span>
      <ArrowRight aria-hidden="true" className="compact-event__arrow" size={17} />
    </Link>
  );
}

function EventTile({ event, index }: { event: CampusEvent; index: number }) {
  return (
    <Link
      className={`event-tile${index % 3 === 1 ? " event-tile--offset" : ""}`}
      to={`/events/${event.id}`}
    >
      <EventPoster event={event} />
      <div className="event-tile__body">
        <div className="event-meta">
          <span>{displayValue(event.category)}</span>
          <span>{priceLabel(event.ticket_price)}</span>
        </div>
        <h3>{displayValue(event.event_name)}</h3>
        <EventFacts event={event} />
      </div>
    </Link>
  );
}

export function DiscoverPage() {
  const [events, setEvents] = useState<CampusEvent[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [range, setRange] = useState<DateRange>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [categoryError, setCategoryError] = useState("");
  const [retry, setRetry] = useState(0);
  const searchInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    getCategories()
      .then(({ categories: available }) => {
        setCategories(available);
        setCategoryError("");
      })
      .catch((cause: unknown) => {
        setCategoryError(
          cause instanceof ApiError
            ? cause.message
            : "Categories could not be loaded.",
        );
      });
  }, []);

  useEffect(() => {
    function handleSearchShortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchInput.current?.focus();
      }
    }
    window.addEventListener("keydown", handleSearchShortcut);
    return () => window.removeEventListener("keydown", handleSearchShortcut);
  }, []);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError("");
      getEvents({
        search: search.trim() || undefined,
        category: category || undefined,
        ...eventDateRange(range),
      })
        .then((result) => {
          if (active) setEvents(result.events);
        })
        .catch((cause: unknown) => {
          if (active) {
            setError(
              cause instanceof ApiError
                ? cause.message
                : "Events could not be loaded. Please try again.",
            );
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, search ? 220 : 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [category, range, retry, search]);

  const todayLabel = useMemo(
    () =>
      new Intl.DateTimeFormat("en", {
        weekday: "long",
        month: "long",
        day: "numeric",
      }).format(new Date()),
    [],
  );
  const featured = events[0];
  const supportingEvents = events.slice(1, 3);
  const remainingEvents = events.slice(3);
  const hasActiveFilters = Boolean(search.trim() || category || range !== "all");

  return (
    <div className="page-wrap discover-page">
      <section className="discover-intro">
        <div>
          <p className="eyebrow eyebrow--green">CAMPUS, IN GOOD COMPANY</p>
          <h1>Events, around campus.</h1>
          <p className="page-deck">
            Talks, workshops, club nights and the things in between.
          </p>
        </div>
        <div className="today-note">
          <span className="today-note__dot" />
          <span>{todayLabel}</span>
        </div>
      </section>

      <section aria-label="Find events" className="discovery-controls">
        <label className="search-field">
          <Search aria-hidden="true" size={19} />
          <span className="sr-only">Search events, places or categories</span>
          <input
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search events, places or categories"
            ref={searchInput}
            type="search"
            value={search}
          />
          <kbd>Ctrl/⌘ K</kbd>
        </label>
        <div aria-label="Date range" className="range-switch" role="group">
          {(["all", "week", "month"] as const).map((value) => (
            <button
              aria-pressed={range === value}
              className={range === value ? "is-selected" : ""}
              key={value}
              onClick={() => setRange(value)}
              type="button"
            >
              {value === "all" ? "Any time" : value === "week" ? "This week" : "This month"}
            </button>
          ))}
        </div>
      </section>

      <section aria-label="Browse by category" className="category-row">
        <SlidersHorizontal aria-hidden="true" size={16} />
        <button
          aria-pressed={!category}
          className={!category ? "category-filter is-selected" : "category-filter"}
          onClick={() => setCategory("")}
          type="button"
        >
          All events
        </button>
        {categories.map((item) => (
          <button
            aria-pressed={category === item}
            className={category === item ? "category-filter is-selected" : "category-filter"}
            key={item}
            onClick={() => setCategory(category === item ? "" : item)}
            type="button"
          >
            {item}
          </button>
        ))}
      </section>

      {error && (
        <div className="inline-alert inline-alert--error" role="alert">
          <span>{error}</span>
          <button onClick={() => setRetry((value) => value + 1)} type="button">
            Try again
          </button>
        </div>
      )}
      {!error && categoryError && (
        <div className="inline-alert inline-alert--warning" role="status">
          {categoryError}
        </div>
      )}

      {loading ? (
        <section aria-label="Loading events" className="event-loading">
          <div className="skeleton skeleton--feature" />
          <div className="skeleton-stack">
            <div className="skeleton skeleton--line" />
            <div className="skeleton skeleton--line" />
          </div>
        </section>
      ) : events.length === 0 ? (
        <section className="discovery-empty">
          <span className="empty-mark" aria-hidden="true">
            <CalendarDays size={23} />
          </span>
          <div>
            <p className="eyebrow eyebrow--green">A LITTLE ROOM IN YOUR CALENDAR</p>
            <h2>{hasActiveFilters ? "Nothing matches just yet." : "The next good thing starts here."}</h2>
            <p>
              {hasActiveFilters
                ? "Try a different search or clear the selected filters."
                : "There are no accepted events to show. Add an announcement and it will appear here after review."}
            </p>
            {hasActiveFilters ? (
              <button
                className="text-link text-button"
                onClick={() => {
                  setSearch("");
                  setCategory("");
                  setRange("all");
                }}
                type="button"
              >
                Clear filters <ArrowRight aria-hidden="true" size={16} />
              </button>
            ) : (
              <Link className="button button--primary" to="/submit">
                Add an announcement <ArrowRight aria-hidden="true" size={16} />
              </Link>
            )}
          </div>
        </section>
      ) : (
        <>
          <section aria-label="Upcoming events" className="feature-layout">
            <div className="feature-layout__main">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">UP NEXT</p>
                  <h2>Make a little time.</h2>
                </div>
                <span className="section-count">
                  {events.length} {events.length === 1 ? "event" : "events"}
                </span>
              </div>
              {featured && <FeaturedEvent event={featured} />}
            </div>
            <aside className="feature-layout__aside">
              <div className="section-heading section-heading--aside">
                <div>
                  <p className="eyebrow">ALSO COMING UP</p>
                  <h2>On the calendar</h2>
                </div>
              </div>
              {supportingEvents.length ? (
                <div className="compact-list">
                  {supportingEvents.map((event) => (
                    <CompactEvent event={event} key={event.id} />
                  ))}
                </div>
              ) : (
                <div className="aside-note">
                  <p>One event at a time is a fine place to start.</p>
                  <Link to="/submit">
                    Add an announcement <ArrowRight aria-hidden="true" size={15} />
                  </Link>
                </div>
              )}
              <div className="review-note">
                <span className="review-note__line" />
                <p>
                  Every event is checked by a person before it joins the calendar.
                </p>
              </div>
            </aside>
          </section>

          {remainingEvents.length > 0 && (
            <section aria-label="More campus events" className="more-events">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">THE REST OF THE WEEK</p>
                  <h2>Worth stepping out for.</h2>
                </div>
              </div>
              <div className="event-grid">
                {remainingEvents.map((event, index) => (
                  <EventTile event={event} index={index} key={event.id} />
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
