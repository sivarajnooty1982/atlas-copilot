export type Severity = "low" | "medium" | "high" | "critical";

export interface TicketSummary {
  severity: Severity;
  category: string;
  entities: string[];
  summary: string;
}

export interface SummaryRecord extends TicketSummary {
  ticketId: string;
  subject: string;
  requestId: string | null;
  createdAt: Date;
}

export type ChatRole = "user" | "assistant";

export interface ChatSource {
  index: number;
  title: string;
  source: string;
  excerpt: string;
}

export interface ChatMessage {
  id: string;
  role: ChatRole;
  content: string;
  status: "sending" | "sent" | "error";
  sources?: ChatSource[];
}