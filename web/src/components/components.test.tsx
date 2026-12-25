import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Badge } from "./Badge";
import { Button } from "./Button";
import { Card } from "./Card";
import { EmptyState } from "./EmptyState";
import { MessageBubble } from "./MessageBubble";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { Toast } from "./Toast";

describe("shared components", () => {
  it("renders a typed button variant and respects disabled state", () => {
    render(
      <Button disabled variant="secondary">
        Save changes
      </Button>,
    );

    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  });

  it("renders a semantic badge tone", () => {
    render(<Badge tone="amber">High</Badge>);

    expect(screen.getByText("High")).toHaveClass("badge-amber");
  });

  it("composes a semantic card with a loading skeleton", () => {
    render(
      <Card aria-label="summary card" as="article">
        <Skeleton data-testid="summary-skeleton" height="12px" width="60%" />
      </Card>,
    );

    expect(screen.getByRole("article", { name: "summary card" })).toBeVisible();
    expect(screen.getByTestId("summary-skeleton")).toHaveAttribute(
      "aria-hidden",
      "true",
    );
  });

  it("composes an empty state with an action", () => {
    render(
      <EmptyState
        action={<Button>Create summary</Button>}
        description="Nothing has been summarized yet."
        title="No summaries"
      />,
    );

    expect(screen.getByRole("heading", { name: "No summaries" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Create summary" })).toBeVisible();
  });

  it("labels a copilot message", () => {
    render(
      <MessageBubble author="copilot" label="SUMMARY">
        The reset link expired.
      </MessageBubble>,
    );

    expect(screen.getByText("SUMMARY")).toBeVisible();
    expect(screen.getByText("The reset link expired.")).toBeVisible();
  });

  it("closes a modal with Escape", () => {
    const onClose = vi.fn();
    render(
      <Modal onClose={onClose} open title="Ticket details">
        <p>Ticket form</p>
      </Modal>,
    );

    fireEvent.keyDown(document, { key: "Escape" });

    expect(onClose).toHaveBeenCalledOnce();
  });

  it("dismisses a toast", () => {
    const onDismiss = vi.fn();
    render(<Toast message="Summary created" onDismiss={onDismiss} />);

    fireEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));

    expect(onDismiss).toHaveBeenCalledOnce();
  });
});