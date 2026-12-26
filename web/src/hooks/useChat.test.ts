import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useChat } from "./useChat";

describe("useChat", () => {
  it("adds a message optimistically and replaces it with a sent response", async () => {
    let resolveSend!: (reply: string) => void;
    const sender = vi.fn(
      () => new Promise<string>((resolve) => {
        resolveSend = resolve;
      }),
    );
    const { result } = renderHook(() => useChat(sender));

    act(() => {
      result.current.setInput("Reset the customer account");
    });
    act(() => {
      void result.current.send();
    });

    expect(result.current.isLoading).toBe(true);
    expect(result.current.messages).toHaveLength(1);
    expect(result.current.messages[0]).toMatchObject({
      role: "user",
      content: "Reset the customer account",
      status: "sending",
    });

    await act(async () => resolveSend("The account can be reset from the admin console."));

    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[1]).toMatchObject({
      role: "assistant",
      content: "The account can be reset from the admin console.",
      status: "sent",
    });
  });

  it("rolls back the optimistic message and exposes a recoverable error", async () => {
    const sender = vi.fn().mockRejectedValue(new Error("The chat service is unavailable."));
    const { result } = renderHook(() => useChat(sender));

    await act(async () => {
      await result.current.send("Try to help");
    });

    expect(result.current.messages).toHaveLength(0);
    expect(result.current.isLoading).toBe(false);
    expect(result.current.error).toBe("The chat service is unavailable.");
  });

  it("rejects blank submissions", async () => {
    const sender = vi.fn().mockResolvedValue("Reply");
    const { result } = renderHook(() => useChat(sender));

    await act(async () => {
      await result.current.send("   ");
    });

    expect(sender).not.toHaveBeenCalled();
    expect(result.current.messages).toHaveLength(0);
  });
});
