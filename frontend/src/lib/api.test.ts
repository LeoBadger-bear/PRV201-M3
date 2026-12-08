import { describe, expect, it, vi } from "vitest";
import { ApiError, getEvents, submitText } from "./api";

describe("CampusFlow API client", () => {
  it("encodes live event filters as query parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ events: [], total: 0 }), {
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getEvents({ search: "open mic", category: "Music" });

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/events?search=open+mic&category=Music",
      undefined,
    );
  });

  it("sends original announcement text and date to the backend", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          source_id: "source-1",
          processing_status: "completed",
          errors: [],
          review_flags: [],
          event: {},
        }),
        { headers: { "Content-Type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await submitText("Open Mic, Friday at 7 PM.", "2027-01-01");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/announcements/text",
      expect.objectContaining({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: "Open Mic, Friday at 7 PM.",
          send_date: "2027-01-01",
        }),
      }),
    );
  });

  it("surfaces API validation details instead of hiding them", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Announcement text cannot be empty." }), {
          status: 422,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(submitText("", "2027-01-01")).rejects.toMatchObject({
      name: "ApiError",
      message: "Announcement text cannot be empty.",
      status: 422,
    } satisfies Partial<ApiError>);
  });
});
