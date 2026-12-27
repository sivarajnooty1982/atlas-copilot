import type {
  AgentTraceStep,
  TeamApprovalRequest,
  TicketSummary,
} from "../types";

export interface SummarizeTicketRequest {
  ticket_id: string;
  subject: string;
  description: string;
}

export interface SummarizeTicketResponse {
  result: TicketSummary;
  requestId: string | null;
}

export interface ChatSource {
  index: number;
  title: string;
  source: string;
  excerpt: string;
}

export interface AskResponse {
  answer: string;
  citations: ChatSource[];
}

export async function askAtlas(question: string): Promise<AskResponse> {
  const response = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!response.ok) {
    throw new Error(`Knowledge request failed (${response.status})`);
  }
  return (await response.json()) as AskResponse;
}

export async function streamTeam(
  question: string,
  onEvent: (event:
    | { type: "status"; status: "thinking" | "streaming" }
    | { type: "approval"; approval: TeamApprovalRequest }
    | { type: "team"; detail: Record<string, unknown> }
    | { type: "token"; token: string }) => void,
  sessionId = "web-chat",
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/agent/v3/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, session_id: sessionId }),
    signal,
  });
  if (!response.ok) throw new Error(`Team request failed (${response.status})`);
  if (!response.body) throw new Error("The team stream is unavailable.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let eventType = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventType = line.slice(6).trim();
        if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) {
        const payload = JSON.parse(data) as Record<string, unknown>;
        if (eventType === "status") {
          onEvent({ type: "status", status: payload.status as "thinking" | "streaming" });
        } else if (eventType === "approval") {
          onEvent({ type: "approval", approval: payload as unknown as TeamApprovalRequest });
        } else if (eventType === "team") {
          onEvent({ type: "team", detail: payload });
        } else if (eventType === "token") {
          onEvent({ type: "token", token: String(payload.token ?? "") });
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}

export async function respondToTeamApproval(
  sessionId: string,
  approved: boolean,
): Promise<Record<string, unknown>> {
  const response = await fetch("/api/agent/v3/approval", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, approved }),
  });
  if (!response.ok) throw new Error(`Approval response failed (${response.status})`);
  return (await response.json()) as Record<string, unknown>;
}

export async function streamAgent(
  question: string,
  onEvent: (event:
    | { type: "status"; status: "thinking" | "streaming" }
    | { type: "trace"; trace: AgentTraceStep }
    | { type: "token"; token: string }) => void,
  sessionId = "web-chat",
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/agent/v2/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, session_id: sessionId }),
    signal,
  });
  if (!response.ok) throw new Error(`Agent request failed (${response.status})`);
  if (!response.body) throw new Error("The agent stream is unavailable.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let eventType = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventType = line.slice(6).trim();
        if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) {
        const payload = JSON.parse(data) as Record<string, unknown>;
        if (eventType === "status") {
          onEvent({ type: "status", status: payload.status as "thinking" | "streaming" });
        } else if (eventType === "trace") {
          onEvent({ type: "trace", trace: payload as unknown as AgentTraceStep });
        } else if (eventType === "token") {
          onEvent({ type: "token", token: String(payload.token ?? "") });
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}

export async function streamAtlasAsk(
  question: string,
  onEvent: (event:
    | { type: "status"; status: "thinking" | "streaming" }
    | { type: "sources"; sources: ChatSource[] }
    | { type: "token"; token: string }) => void,
  sessionId = "web-chat",
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/ask/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, session_id: sessionId }),
    signal,
  });
  if (!response.ok) throw new Error(`Knowledge stream failed (${response.status})`);
  if (!response.body) throw new Error("The knowledge stream is unavailable.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let eventType = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventType = line.slice(6).trim();
        if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) {
        const payload = JSON.parse(data) as Record<string, unknown>;
        if (eventType === "status") {
          onEvent({ type: "status", status: payload.status as "thinking" | "streaming" });
        } else if (eventType === "sources") {
          onEvent({ type: "sources", sources: payload.sources as ChatSource[] });
        } else if (eventType === "token") {
          onEvent({ type: "token", token: String(payload.token ?? "") });
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}

interface ApiErrorBody {
  detail?: unknown;
}

export type ChatStreamEvent =
  | { type: "status"; status: "thinking" | "streaming" }
  | { type: "token"; token: string }
  | { type: "done"; summary: TicketSummary; requestId: string }
  | { type: "error"; status: number; detail: string };

export async function streamChat(
  ticket: SummarizeTicketRequest,
  onEvent: (event: ChatStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(ticket),
    signal,
  });

  if (!response.ok) {
    let detail = `Chat request failed (${response.status})`;
    try {
      const body = (await response.json()) as ApiErrorBody;
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Keep the status-based message when the server did not return JSON.
    }
    throw new Error(detail);
  }

  if (!response.body) throw new Error("The chat stream is unavailable.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed = false;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let eventType = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventType = line.slice(6).trim();
        if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (!data) {
        boundary = buffer.indexOf("\n\n");
        continue;
      }
      const payload = JSON.parse(data) as Record<string, unknown>;
      if (eventType === "status") {
        onEvent({ type: "status", status: payload.status as "thinking" | "streaming" });
      } else if (eventType === "token") {
        onEvent({ type: "token", token: String(payload.token ?? "") });
      } else if (eventType === "done") {
        completed = true;
        onEvent({
          type: "done",
          summary: payload.summary as TicketSummary,
          requestId: String(payload.requestId ?? ""),
        });
      } else if (eventType === "error") {
        const detail = String(payload.detail ?? "The chat stream failed");
        onEvent({
          type: "error",
          status: Number(payload.status ?? 500),
          detail,
        });
        throw new Error(detail);
      }
      boundary = buffer.indexOf("\n\n");
    }
  }

  if (!completed) {
    throw new Error("The chat stream ended before the response completed.");
  }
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