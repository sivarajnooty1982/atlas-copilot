import {
  fireEvent,
  cleanup,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";

describe("Atlas support workspace", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("submits a ticket and displays the returned structured summary", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        headers: new Headers({ "X-Request-ID": "request-123" }),
        json: async () => ({
          severity: "high",
          category: "authentication",
          entities: ["reset link"],
          summary: "The customer cannot use the expired reset link.",
        }),
      }),
    );
    render(<App />);

    fireEvent.click(screen.getByRole("button", { name: "New summary" }));
    fireEvent.change(screen.getByLabelText("Ticket ID"), {
      target: { value: "T-204" },
    });
    fireEvent.change(screen.getByLabelText("Subject"), {
      target: { value: "Reset link expired" },
    });
    fireEvent.change(screen.getByLabelText("Description"), {
      target: { value: "The customer cannot sign in." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate summary" }));

    await waitFor(() => {
      expect(screen.getByText("The customer cannot use the expired reset link.")).toBeVisible();
    });
    expect(screen.getByText("T-204")).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent("Ticket summary created.");
  });

  it("shows a recoverable error when the API rejects a summary", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 429,
        json: async () => ({ detail: "Estimated cost exceeds the request cap." }),
      }),
    );
    render(<App />);

    fireEvent.click(screen.getByRole("button", { name: "New summary" }));
    fireEvent.change(screen.getByLabelText("Ticket ID"), {
      target: { value: "T-205" },
    });
    fireEvent.change(screen.getByLabelText("Subject"), {
      target: { value: "Cannot sign in" },
    });
    fireEvent.change(screen.getByLabelText("Description"), {
      target: { value: "Login is failing." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate summary" }));

    expect(
      await screen.findByRole("alert"),
    ).toHaveTextContent("Estimated cost exceeds the request cap.");
    expect(screen.getByRole("heading", { name: "No summaries yet" })).toBeVisible();
  });
});