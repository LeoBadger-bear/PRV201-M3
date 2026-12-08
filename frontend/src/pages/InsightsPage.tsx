import { useEffect, useState } from "react";
import {
  ArrowUpRight,
  BarChart3,
  CheckCircle2,
  Database,
  FileCheck2,
  FlaskConical,
  TriangleAlert,
} from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError, getAnalytics } from "../lib/api";
import type { AnalyticsResponse, EvaluationMetrics } from "../types";

const fieldLabels: Record<string, string> = {
  event_name: "Event name",
  date: "Date",
  time: "Time",
  location: "Location",
  category: "Category",
  ticket_price: "Ticket price",
  food_provided: "Food availability",
};

function percentage(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

function EvaluationPanel({ result }: { result: EvaluationMetrics | null }) {
  if (!result) {
    return (
      <section className="evaluation-empty">
        <FlaskConical aria-hidden="true" size={20} />
        <div>
          <h2>No saved evaluation evidence</h2>
          <p>
            Run the evaluation script to see measured model results here. This page
            never fills missing metrics with sample numbers.
          </p>
        </div>
      </section>
    );
  }

  const { field_extraction: extraction, duplicate_detection: duplicates } =
    result.metrics;
  return (
    <section aria-labelledby="evaluation-heading" className="evaluation-panel">
      <div className="evaluation-panel__header">
        <div>
          <p className="eyebrow eyebrow--green">SAVED MODEL EVALUATION</p>
          <h2 id="evaluation-heading">Extraction quality</h2>
        </div>
        <span className="synthetic-tag">
          <FlaskConical aria-hidden="true" size={14} />
          {result.classification}
        </span>
      </div>
      <p className="evaluation-context">
        {result.metrics.dataset.case_count} announcements ·{" "}
        {result.metrics.dataset.text_count} text ·{" "}
        {result.metrics.dataset.poster_count} posters ·{" "}
        {new Intl.DateTimeFormat("en", {
          dateStyle: "medium",
          timeStyle: "short",
        }).format(new Date(result.metrics.generated_at))}
      </p>

      <div className="evaluation-score-layout">
        <div className="evaluation-overall">
          <span className="eyebrow">OVERALL FIELD ACCURACY</span>
          <strong>{percentage(extraction.overall.accuracy)}</strong>
          <span>
            {extraction.overall.correct} of {extraction.overall.total} labeled fields
          </span>
          <span
            className={
              extraction.overall.target_met
                ? "metric-target metric-target--met"
                : "metric-target"
            }
          >
            {extraction.overall.target_met ? (
              <CheckCircle2 aria-hidden="true" size={14} />
            ) : (
              <TriangleAlert aria-hidden="true" size={14} />
            )}
            {extraction.overall.target_met ? "Target met" : "Below target"} ·{" "}
            {percentage(extraction.overall.target)} target
          </span>
        </div>
        <div className="field-metrics">
          {Object.entries(extraction.fields).map(([field, score]) => (
            <div className="field-metric" key={field}>
              <div>
                <span>{fieldLabels[field] ?? field}</span>
                <strong>{percentage(score.accuracy)}</strong>
              </div>
              <div
                aria-label={`${fieldLabels[field] ?? field}: ${percentage(score.accuracy)}`}
                className="metric-track"
                role="img"
              >
                <span style={{ width: `${score.accuracy * 100}%` }} />
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="evaluation-submetrics">
        <div>
          <span className="eyebrow">MISSING VALUES</span>
          <strong>
            {extraction.missing_values.correct_null_predictions}/
            {extraction.missing_values.count}
          </strong>
          <span>correctly left blank</span>
        </div>
        <div>
          <span className="eyebrow">AMBIGUOUS VALUES</span>
          <strong>
            {extraction.ambiguous_values.safely_handled}/
            {extraction.ambiguous_values.count}
          </strong>
          <span>left unresolved and flagged</span>
        </div>
      </div>

      <div className="duplicate-evaluation">
        <div>
          <span className="eyebrow">DUPLICATE DETECTION</span>
          <h3>
            {percentage(duplicates.accuracy)} accuracy
            <span className="metric-target">
              {duplicates.target_met ? "Target met" : "Below target"} ·{" "}
              {percentage(duplicates.target)} target
            </span>
          </h3>
          <p>
            {duplicates.total_pairs} labeled pairs, including distinct events with
            similar names.
          </p>
        </div>
        <dl className="duplicate-score-list">
          <div>
            <dt>Precision</dt>
            <dd>{percentage(duplicates.precision)}</dd>
          </div>
          <div>
            <dt>Recall</dt>
            <dd>{percentage(duplicates.recall)}</dd>
          </div>
          <div>
            <dt>F1</dt>
            <dd>{percentage(duplicates.f1)}</dd>
          </div>
        </dl>
      </div>
      <a
        className="evidence-link"
        href="/api/analytics/evidence"
        rel="noreferrer"
        target="_blank"
      >
        Evidence saved locally <ArrowUpRight aria-hidden="true" size={15} />
      </a>
    </section>
  );
}

export function InsightsPage() {
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getAnalytics()
      .then(setData)
      .catch((cause: unknown) => {
        setError(
          cause instanceof ApiError
            ? cause.message
            : "Analytics could not be loaded.",
        );
      });
  }, []);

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
  if (!data) {
    return (
      <div className="page-wrap">
        <div aria-label="Loading insights" className="skeleton skeleton--insights" />
      </div>
    );
  }

  const live = data.live_application_data;
  const maximum = Math.max(1, ...Object.values(live.events_by_category));
  return (
    <div className="page-wrap insights-page">
      <header className="insights-intro">
        <div>
          <p className="eyebrow eyebrow--green">PIPELINE & CALENDAR</p>
          <h1>Behind the calendar.</h1>
          <p className="page-deck">
            Live event activity and separately labeled model evaluation evidence.
          </p>
        </div>
        <span className="local-data-label">
          <Database aria-hidden="true" size={15} />
          Local SQLite data
        </span>
      </header>

      <section aria-label="Live calendar data" className="live-overview">
        <div className="live-overview__lead">
          <p className="eyebrow">LIVE APPLICATION DATA</p>
          <h2>What’s on the calendar now.</h2>
          <p>These counts are read from the application database, not the evaluation set.</p>
        </div>
        <div className="live-count">
          <span>Accepted events</span>
          <strong>{live.saved_event_count}</strong>
        </div>
        <div className="live-count">
          <span>Upcoming</span>
          <strong>{live.upcoming_event_count}</strong>
        </div>
        <div className="live-count">
          <span>Waiting for review</span>
          <strong>{live.pending_review_count}</strong>
        </div>
      </section>

      <div className="insights-grid">
        <section className="category-insight">
          <div className="section-heading">
            <div>
              <p className="eyebrow">ACCEPTED EVENTS</p>
              <h2>By category</h2>
            </div>
            <BarChart3 aria-hidden="true" size={18} />
          </div>
          {Object.keys(live.events_by_category).length ? (
            <div className="category-bars">
              {Object.entries(live.events_by_category).map(([label, count]) => (
                <div className="category-bar" key={label}>
                  <div>
                    <span>{label}</span>
                    <strong>{count}</strong>
                  </div>
                  <span className="metric-track">
                    <span style={{ width: `${(count / maximum) * 100}%` }} />
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="quiet-empty">
              No accepted events to summarize yet. Reviewed events appear here.
            </p>
          )}
        </section>

        <section className="pipeline-note">
          <span className="pipeline-note__icon">
            <FileCheck2 aria-hidden="true" size={20} />
          </span>
          <p className="eyebrow">HOW DATA GETS HERE</p>
          <h2>Source first. Human confirmed.</h2>
          <p>
            Announcements are processed locally, then checked against the original
            text or poster before an event is accepted.
          </p>
          <Link className="text-link" to="/review">
            Open the review workspace <ArrowUpRight aria-hidden="true" size={15} />
          </Link>
        </section>
      </div>

      <EvaluationPanel result={data.evaluation} />
      <p className="analytics-footnote">
        Synthetic evaluation results describe a manually labeled test set. They do
        not represent live campus event activity.
      </p>
    </div>
  );
}
