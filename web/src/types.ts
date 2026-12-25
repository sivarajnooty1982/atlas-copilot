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