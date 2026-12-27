import { useEffect, useState, type FormEvent } from "react";
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  Bell,
  Bot,
  CircleHelp,
  Command,
  FileText,
  Files,
  Gauge,
  Inbox,
  LayoutDashboard,
  LoaderCircle,
  Plus,
  Search,
  Sparkles,
  X,
} from "lucide-react";

import {
  respondToTeamApproval,
  streamTeam,
  summarizeTicket,
} from "./lib/api";
import type { TeamApprovalRequest } from "./types";
import { useChat } from "./hooks/useChat";
import type { Severity, SummaryRecord } from "./types";
import {
  Badge,
  Button,
  ChatPanel,
  Card,
  EmptyState,
  MessageBubble,
  Modal,
  Skeleton,
  Toast,
} from "./components";

type Page = "overview" | "summaries" | "knowledge";
type ToastMessage = { tone: "success" | "error"; message: string } | null;

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "summaries", label: "Summaries", icon: FileText },
  { id: "knowledge", label: "Knowledge", icon: Files },
] as const satisfies ReadonlyArray<{
  id: Page;
  label: string;
  icon: typeof LayoutDashboard;
}>;

const severityTone: Record<Severity, "green" | "amber" | "red" | "blue"> = {
  low: "green",
  medium: "blue",
  high: "amber",
  critical: "red",
};

const emptyTicket = { ticketId: "", subject: "", description: "" };

function severityLabel(severity: Severity): string {
  return severity.charAt(0).toUpperCase() + severity.slice(1);
}

function App() {
  const [activePage, setActivePage] = useState<Page>("overview");
  const [summaries, setSummaries] = useState<SummaryRecord[]>([]);
  const [selected, setSelected] = useState<SummaryRecord | null>(null);
  const [isModalOpen, setModalOpen] = useState(false);
  const [isSubmitting, setSubmitting] = useState(false);
  const [ticket, setTicket] = useState(emptyTicket);
  const [searchQuery, setSearchQuery] = useState("");
  const [toast, setToast] = useState<ToastMessage>(null);
  const [agentMetrics, setAgentMetrics] = useState<Record<string, number>>({});
  const [evaluationMetrics, setEvaluationMetrics] = useState<Record<string, number>>({});
  const [teamApproval, setTeamApproval] =
    useState<TeamApprovalRequest | null>(null);
  useEffect(() => {
    Promise.all([fetch("/api/metrics"), fetch("/api/evaluations")])
      .then(async ([metricsResponse, evaluationResponse]) => {
        if (metricsResponse.ok) {
          const payload = await metricsResponse.json();
          setAgentMetrics(
            (payload?.agent as Record<string, number> | undefined) ?? {},
          );
        }
        if (evaluationResponse.ok) {
          const payload = await evaluationResponse.json();
          setEvaluationMetrics(
            (payload as Record<string, number> | undefined) ?? {},
          );
        }
      })
      .catch(() => undefined);
  }, []);

  const chat = useChat(async (
    content,
    onToken,
    onStatus,
    _onSources,
    _onTrace,
    _onApproval,
    signal,
  ) => {
    await streamTeam(
      content,
      (event) => {
        if (event.type === "status") onStatus?.(event.status);
        if (event.type === "approval") setTeamApproval(event.approval);
        if (event.type === "token") onToken?.(event.token);
      },
      "web-chat",
      signal,
    );
  });

  const query = searchQuery.trim().toLowerCase();
  const filteredSummaries = query
    ? summaries.filter((summary) =>
        `${summary.ticketId} ${summary.subject} ${summary.category}`
          .toLowerCase()
          .includes(query),
      )
    : summaries;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    try {
      const response = await summarizeTicket({
        ticket_id: ticket.ticketId,
        subject: ticket.subject,
        description: ticket.description,
      });
      const record: SummaryRecord = {
        ...response.result,
        ticketId: ticket.ticketId,
        subject: ticket.subject,
        requestId: response.requestId,
        createdAt: new Date(),
      };
      setSummaries((current) => [record, ...current]);
      setSelected(record);
      setTicket(emptyTicket);
      setModalOpen(false);
      setToast({ tone: "success", message: "Ticket summary created." });
    } catch (error) {
      setToast({
        tone: "error",
        message:
          error instanceof Error ? error.message : "The summary request failed.",
      });
    } finally {
      setSubmitting(false);
    }
  }

  async function respondToApproval(approved: boolean) {
    if (!teamApproval) return;
    try {
      await respondToTeamApproval("web-chat", approved);
      setTeamApproval(null);
      setToast({
        tone: approved ? "success" : "error",
        message: approved
          ? "External write approved and applied."
          : "External write denied. No action was performed.",
      });
    } catch (error) {
      setToast({
        tone: "error",
        message:
          error instanceof Error ? error.message : "Approval response failed.",
      });
    }
  }

  function closeModal() {
    if (!isSubmitting) setModalOpen(false);
  }

  const pageTitle =
    activePage === "overview"
      ? "Support overview"
      : activePage === "summaries"
        ? "Ticket summaries"
        : "Knowledge sources";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#overview" onClick={() => setActivePage("overview")}>
          <span className="brand-mark" aria-hidden="true">
            <Command size={19} strokeWidth={2.4} />
          </span>
          <span className="brand-copy">
            <strong>atlas</strong>
            <span>SUPPORT COPILOT</span>
          </span>
        </a>

        <div className="workspace-switcher">
          <span className="workspace-avatar">A</span>
          <span className="workspace-label">
            <strong>Atlas workspace</strong>
            <small>Local environment</small>
          </span>
          <ArrowDownRight aria-hidden="true" size={15} />
        </div>

        <nav aria-label="Main navigation" className="primary-nav">
          <p className="nav-caption">WORKSPACE</p>
          {navigation.map(({ id, label, icon: Icon }) => (
            <button
              aria-current={activePage === id ? "page" : undefined}
              className={`nav-link ${activePage === id ? "nav-link-active" : ""}`}
              key={id}
              onClick={() => setActivePage(id)}
              type="button"
            >
              <Icon aria-hidden="true" size={18} strokeWidth={1.8} />
              <span>{label}</span>
              {id === "summaries" && summaries.length > 0 && (
                <span className="nav-count">{summaries.length}</span>
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-rule" />
          <button
            className="nav-link support-link"
            onClick={() => setToast({ tone: "success", message: "You are all caught up." })}
            type="button"
          >
            <CircleHelp aria-hidden="true" size={18} strokeWidth={1.8} />
            <span>Help & support</span>
          </button>
          <div className="profile-row">
            <span className="profile-avatar">S</span>
            <span className="profile-copy">
              <strong>Workspace user</strong>
              <small>Administrator</small>
            </span>
            <button
              aria-label="Close sidebar profile details"
              className="profile-action"
              onClick={() => setToast({ tone: "success", message: "Profile settings are coming soon." })}
              title="Profile settings"
              type="button"
            >
              <X size={15} />
            </button>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>ATLAS</span>
            <span className="breadcrumb-slash">/</span>
            <strong>{activePage.toUpperCase()}</strong>
          </div>
          <div className="topbar-tools">
            <label className="search-field">
              <Search aria-hidden="true" size={16} />
              <span className="sr-only">Search summaries</span>
              <input
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search summaries"
                type="search"
                value={searchQuery}
              />
            </label>
            <span aria-hidden="true" className="topbar-divider" />
            <button
              aria-label="Notifications"
              className="top-icon-button"
              onClick={() => setToast({ tone: "success", message: "No new notifications." })}
              title="Notifications"
              type="button"
            >
              <Bell size={18} strokeWidth={1.8} />
              <span className="notification-dot" />
            </button>
            <span className="topbar-avatar">S</span>
          </div>
        </header>

        <div className="page-content page-enter">
          <section className="page-heading">
            <div>
              <div className="eyebrow heading-eyebrow">
                <span className="eyebrow-mark" />
                SUPPORT OPERATIONS
              </div>
              <h1>{pageTitle}</h1>
              <p>
                {activePage === "knowledge"
                  ? "Keep trusted answers close to every support conversation."
                  : "Turn incoming issues into clear signals your team can act on."}
              </p>
            </div>
            <Button
              icon={<Plus aria-hidden="true" size={17} />}
              onClick={() => setModalOpen(true)}
            >
              New summary
            </Button>
          </section>

          {activePage === "knowledge" ? (
            <Card className="knowledge-empty-panel">
              <EmptyState
                action={
                  <Button
                    onClick={() => setActivePage("overview")}
                    variant="secondary"
                  >
                    Return to overview
                  </Button>
                }
                description="Documents ingested by Atlas appear here, ready to support future answers."
                icon={<Files aria-hidden="true" size={23} />}
                title="No knowledge sources yet"
              />
            </Card>
          ) : (
            <>
              <section aria-label="Workspace metrics" className="metric-grid">
                <Card className="metric-card">
                  <div className="metric-topline">
                    <span className="metric-icon metric-icon-green">
                      <Sparkles aria-hidden="true" size={17} />
                    </span>
                    <Badge tone="green">THIS SESSION</Badge>
                  </div>
                  <p className="metric-label">Summaries created</p>
                  <div className="metric-value-row">
                    <strong className="metric-value">{summaries.length}</strong>
                    <span className="metric-note">
                      {summaries.length === 1 ? "ticket" : "tickets"}
                    </span>
                  </div>
                </Card>
                <Card className="metric-card">
                  <div className="metric-topline">
                    <span className="metric-icon metric-icon-coral">
                      <Gauge aria-hidden="true" size={17} />
                    </span>
                    <span className="metric-context">MODEL OUTPUT</span>
                  </div>
                  <p className="metric-label">Latest severity</p>
                  <div className="metric-value-row">
                    {summaries[0] ? (
                      <Badge tone={severityTone[summaries[0].severity]}>
                        {severityLabel(summaries[0].severity)}
                      </Badge>
                    ) : (
                      <strong className="metric-placeholder">--</strong>
                    )}
                  </div>
                </Card>
                <Card className="metric-card metric-card-dark">
                  <div className="metric-topline">
                    <span className="metric-icon metric-icon-sun">
                      <Activity aria-hidden="true" size={17} />
                    </span>
                    <span className="metric-context metric-context-light">
                      REQUEST STATUS
                    </span>
                  </div>
                  <p className="metric-label metric-label-light">Latest request</p>
                  <div className="metric-value-row">
                    <strong className="metric-status">
                      {summaries[0] ? "Complete" : "Ready"}
                    </strong>
                    <span className="status-indicator" />
                  </div>
                </Card>
                <Card className="metric-card">
                  <div className="metric-topline">
                    <span className="metric-icon metric-icon-green">
                      <Activity aria-hidden="true" size={17} />
                    </span>
                    <span className="metric-context">OBSERVABILITY</span>
                  </div>
                  <p className="metric-label">Agent p95 / cost</p>
                  <div className="metric-value-row">
                    <strong className="metric-value">
                      {agentMetrics.latency_ms_p95
                        ? `${agentMetrics.latency_ms_p95.toFixed(0)}ms`
                        : "--"}
                    </strong>
                    <span className="metric-note">
                      ${(agentMetrics.cost_usd_total ?? 0).toFixed(4)}
                    </span>
                  </div>
                </Card>
                <Card className="metric-card">
                  <div className="metric-topline">
                    <span className="metric-icon metric-icon-coral">
                      <Gauge aria-hidden="true" size={17} />
                    </span>
                    <span className="metric-context">CI QUALITY</span>
                  </div>
                  <p className="metric-label">Trajectory pass rate</p>
                  <div className="metric-value-row">
                    <strong className="metric-value">
                      {evaluationMetrics.pass_rate
                        ? `${Math.round(evaluationMetrics.pass_rate * 100)}%`
                        : "--"}
                    </strong>
                    <span className="metric-note">
                      {evaluationMetrics.passed ?? 0}/{evaluationMetrics.total ?? 0}
                    </span>
                  </div>
                </Card>
              </section>

              <section className="workspace-grid">
                <Card className="summaries-panel">
                  <div className="panel-heading">
                    <div>
                      <p className="eyebrow">WORK QUEUE</p>
                      <h2>{activePage === "summaries" ? "All summaries" : "Recent summaries"}</h2>
                    </div>
                    {summaries.length > 0 && (
                      <Badge tone="neutral">{filteredSummaries.length} shown</Badge>
                    )}
                  </div>

                  {filteredSummaries.length === 0 ? (
                    <EmptyState
                      action={
                        <Button
                          icon={<Sparkles aria-hidden="true" size={16} />}
                          onClick={() => setModalOpen(true)}
                          variant="secondary"
                        >
                          Summarize a ticket
                        </Button>
                      }
                      description={
                        searchQuery
                          ? "Try another ticket ID, subject, or category."
                          : "Send a ticket through the model to see its signals here."
                      }
                      icon={<Inbox aria-hidden="true" size={23} />}
                      title={searchQuery ? "No matches found" : "No summaries yet"}
                    />
                  ) : (
                    <div className="summary-list">
                      {filteredSummaries.map((summary) => (
                        <button
                          aria-pressed={selected?.requestId === summary.requestId}
                          className={`summary-row ${selected?.requestId === summary.requestId ? "summary-row-selected" : ""}`}
                          key={summary.requestId ?? summary.ticketId}
                          onClick={() => setSelected(summary)}
                          type="button"
                        >
                          <span className="summary-row-icon">
                            <FileText aria-hidden="true" size={18} />
                          </span>
                          <span className="summary-row-main">
                            <span className="summary-row-title">{summary.subject}</span>
                            <span className="summary-row-meta">
                              {summary.ticketId} / {summary.category}
                            </span>
                          </span>
                          <Badge tone={severityTone[summary.severity]}>
                            {severityLabel(summary.severity)}
                          </Badge>
                          <span className="summary-row-time">
                            {summary.createdAt.toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                </Card>

                <Card className="detail-panel">
                  <div className="panel-heading detail-heading">
                    <div>
                      <p className="eyebrow">COPILOT SIGNAL</p>
                      <h2>Summary detail</h2>
                    </div>
                    <span className="detail-sparkle">
                      <Sparkles aria-hidden="true" size={17} />
                    </span>
                  </div>
                  {selected ? (
                    <div className="detail-content">
                      <div className="detail-ticket-line">
                        <span>{selected.ticketId}</span>
                        <Badge tone={severityTone[selected.severity]}>
                          {severityLabel(selected.severity)}
                        </Badge>
                      </div>
                      <h3>{selected.subject}</h3>
                      <p className="detail-category">{selected.category}</p>
                      <MessageBubble author="copilot" label="SUMMARY">
                        {selected.summary}
                      </MessageBubble>
                      <div className="entity-block">
                        <span className="field-label">ENTITIES</span>
                        <div className="entity-list">
                          {selected.entities.map((entity) => (
                            <Badge key={entity} tone="neutral">
                              {entity}
                            </Badge>
                          ))}
                        </div>
                      </div>
                      {selected.requestId && (
                        <p className="request-reference">
                          Request <code>{selected.requestId.slice(0, 8)}</code>
                        </p>
                      )}
                    </div>
                  ) : (
                    <EmptyState
                      description="Select a summary to inspect its category, entities, and key signal."
                      icon={<Bot aria-hidden="true" size={22} />}
                      title="Nothing selected"
                    />
                  )}
                </Card>
              </section>

              {activePage === "overview" && <ChatPanel chat={chat} />}

              <section aria-label="Service information" className="service-strip">
                <div className="service-strip-label">
                  <span className="service-led" />
                  <span>LOCAL API</span>
                </div>
                <p>Atlas summarization service</p>
                <span className="service-route">POST /summarize</span>
                <ArrowUpRight aria-hidden="true" size={16} />
              </section>
            </>
          )}
        </div>
      </main>

      <Modal
        description="Add the ticket details and Atlas will return a validated summary."
        footer={
          <>
            <Button disabled={isSubmitting} onClick={closeModal} variant="quiet">
              Cancel
            </Button>
            <Button
              disabled={isSubmitting}
              form="summary-form"
              icon={
                isSubmitting ? (
                  <LoaderCircle aria-hidden="true" className="spin" size={16} />
                ) : (
                  <Sparkles aria-hidden="true" size={16} />
                )
              }
              type="submit"
            >
              {isSubmitting ? "Summarizing" : "Generate summary"}
            </Button>
          </>
        }
        onClose={closeModal}
        open={isModalOpen}
        title="Summarize a ticket"
      >
        <form className="ticket-form" id="summary-form" onSubmit={handleSubmit}>
          <label>
            Ticket ID
            <input
              autoComplete="off"
              maxLength={100}
              onChange={(event) =>
                setTicket((current) => ({ ...current, ticketId: event.target.value }))
              }
              placeholder="e.g. T-104"
              required
              value={ticket.ticketId}
            />
          </label>
          <label>
            Subject
            <input
              maxLength={500}
              onChange={(event) =>
                setTicket((current) => ({ ...current, subject: event.target.value }))
              }
              placeholder="What does the customer need?"
              required
              value={ticket.subject}
            />
          </label>
          <label>
            Description
            <textarea
              maxLength={10_000}
              onChange={(event) =>
                setTicket((current) => ({ ...current, description: event.target.value }))
              }
              placeholder="Paste the ticket details..."
              required
              rows={5}
              value={ticket.description}
            />
          </label>
          {isSubmitting && (
            <div aria-label="Waiting for model response" className="loading-preview">
              <Skeleton height="13px" width="35%" />
              <Skeleton height="42px" />
            </div>
          )}
        </form>
      </Modal>

      <Modal
        description="A Resolver specialist proposed a consequential external write."
        footer={
          <>
            <Button onClick={() => void respondToApproval(false)} variant="quiet">
              Deny
            </Button>
            <Button onClick={() => void respondToApproval(true)} variant="primary">
              Approve write
            </Button>
          </>
        }
        onClose={() => setTeamApproval(null)}
        open={teamApproval !== null}
        title="Approval required"
      >
        {teamApproval && (
          <div className="approval-request">
            <p><strong>Target:</strong> {teamApproval.write.target}</p>
            <p><strong>Requested action:</strong> {teamApproval.write.summary}</p>
          </div>
        )}
      </Modal>

      {toast && (
        <Toast
          message={toast.message}
          onDismiss={() => setToast(null)}
          tone={toast.tone}
        />
      )}
    </div>
  );
}

export default App;