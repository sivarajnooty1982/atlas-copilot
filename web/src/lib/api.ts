import type { TicketSummary } from "../types";

export interface SummarizeTicketRequest {
  ticket_id: string;
  subject: string;
  description: string;
}

export interface SummarizeTicketResponse {
  result: TicketSummary;
  requestId: string | null;
}

interface ApiErrorBody {
  detail?: unknown;
}

export async function summarizeTicket(
  ticket: SummarizeTicketRequest,
): Promise<SummarizeTicketResponse> {
  const response = await fetch("/api/summarize", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(ticket),
  });

  if (!response.ok) {
    let detail = `Summarization failed (${response.status})`;
    try {
      const body = (await response.json()) as ApiErrorBody;
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Keep the status-based message when the server did not return JSON.
    }
    throw new Error(detail);
  }

  return {
    result: (await response.json()) as TicketSummary,
    requestId: response.headers.get("X-Request-ID"),
  };
}