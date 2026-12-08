import type {
  AnalyticsResponse,
  CampusEvent,
  EventFields,
  EventListResponse,
  ExtractionResponse,
  ReviewListResponse,
  ReviewRecord,
} from "../types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError(
      "CampusFlow could not reach the local service. Check that the API is running.",
      0,
    );
  }

  const contentType = response.headers.get("content-type") ?? "";
  const payload = contentType.includes("application/json")
    ? await response.json()
    : null;
  if (!response.ok) {
    const detail = payload?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item: { msg?: string }) => item.msg).filter(Boolean).join(" ")
          : `The request failed (${response.status}).`;
    throw new ApiError(message, response.status);
  }
  return payload as T;
}

export interface EventFilters {
  search?: string;
  category?: string;
  start_date?: string;
  end_date?: string;
}

export function getEvents(filters: EventFilters = {}): Promise<EventListResponse> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value);
  }
  const query = params.size ? `?${params.toString()}` : "";
  return request(`/api/events${query}`);
}

export function getEvent(id: string): Promise<CampusEvent> {
  return request(`/api/events/${encodeURIComponent(id)}`);
}

export function getCategories(): Promise<{ categories: string[] }> {
  return request("/api/categories");
}

export function getReviewQueue(): Promise<ReviewListResponse> {
  return request("/api/review");
}

export function getReview(sourceId: string): Promise<ReviewRecord> {
  return request(`/api/review/${encodeURIComponent(sourceId)}`);
}

export function submitText(
  text: string,
  sendDate: string,
): Promise<ExtractionResponse> {
  return request("/api/announcements/text", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, send_date: sendDate }),
  });
}

export function submitPoster(
  file: File,
  sendDate: string,
): Promise<ExtractionResponse> {
  const body = new FormData();
  body.set("send_date", sendDate);
  body.set("file", file);
  return request("/api/announcements/poster", { method: "POST", body });
}

export function retryExtraction(sourceId: string): Promise<ExtractionResponse> {
  return request(`/api/review/${encodeURIComponent(sourceId)}/retry`, {
    method: "POST",
  });
}

export function decideReview(
  sourceId: string,
  payload: {
    decision: "accepted" | "duplicate" | "rejected";
    event?: EventFields;
    duplicate_event_id?: number;
  },
): Promise<{ decision: string; event_id: number | null }> {
  return request(`/api/review/${encodeURIComponent(sourceId)}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getAnalytics(): Promise<AnalyticsResponse> {
  return request("/api/analytics");
}
