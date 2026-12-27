import { useEffect, useRef, useState, type FormEvent } from "react";

import type {
  AgentTraceStep,
  ChatMessage,
  ChatSource,
  TeamApprovalRequest,
} from "../types";

export type ChatStreamStatus = "thinking" | "streaming" | "stopped" | "sent";
export type ChatSender = (
  content: string,
  onToken?: (token: string) => void,
  onStatus?: (status: ChatStreamStatus) => void,
  onSources?: (sources: ChatSource[]) => void,
  onTrace?: (trace: AgentTraceStep) => void,
  onApproval?: (approval: TeamApprovalRequest) => void,
  signal?: AbortSignal,
) => Promise<string | void>;

const createId = () =>
  globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;

const defaultSender: ChatSender = async (content) =>
  `I’m ready to help with “${content}”. The Atlas API will be connected next.`;

export function useChat(sender: ChatSender = defaultSender) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isLoading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<ChatStreamStatus | "idle">("idle");
  const [lastSent, setLastSent] = useState("");
  const mountedRef = useRef(true);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortRef.current?.abort();
    };
  }, []);

  async function send(content = input) {
    const trimmed = content.trim();
    if (!trimmed || isLoading) return;

    const optimisticId = createId();
    const assistantId = createId();
    const controller = new AbortController();
    abortRef.current = controller;
    setLastSent(trimmed);
    setError(null);
    setStatus("thinking");
    setInput("");
    setLoading(true);
    setMessages((current) => [
      ...current,
      { id: optimisticId, role: "user", content: trimmed, status: "sending" },
    ]);

    try {
      const reply = await sender(
        trimmed,
        (token) => {
          if (!mountedRef.current) return;
          setMessages((current) => {
            const existing = current.find((message) => message.id === assistantId);
            if (existing) {
              return current.map((message) =>
                message.id === assistantId
                  ? { ...message, content: message.content + token }
                  : message,
              );
            }
            return [
              ...current,
              { id: assistantId, role: "assistant", content: token, status: "sending" },
            ];
          });
        },
        (nextStatus) => {
          if (mountedRef.current) setStatus(nextStatus);
        },
        (sources) => {
          if (!mountedRef.current) return;
          setMessages((current) => {
            const existing = current.find((message) => message.id === assistantId);
            if (existing) {
              return current.map((message) =>
                message.id === assistantId ? { ...message, sources } : message,
              );
            }
            return [
              ...current,
              { id: assistantId, role: "assistant", content: "", status: "sending", sources },
            ];
          });
        },
        (trace) => {
          if (!mountedRef.current) return;
          setMessages((current) => {
            const existing = current.find((message) => message.id === assistantId);
            if (existing) {
              return current.map((message) =>
                message.id === assistantId
                  ? { ...message, traces: [...(message.traces ?? []), trace] }
                  : message,
              );
            }
            return [
              ...current,
              {
                id: assistantId,
                role: "assistant",
                content: "",
                status: "sending",
                traces: [trace],
              },
            ];
          });
        },
        (approval) => {
          void approval;
        },
        controller.signal,
      );

      if (!mountedRef.current) return;
      setMessages((current) => {
        const withUserSent = current.map((message) =>
          message.id === optimisticId ? { ...message, status: "sent" as const } : message,
        );
        if (typeof reply === "string") {
          return [
            ...withUserSent,
            { id: assistantId, role: "assistant", content: reply, status: "sent" },
          ];
        }
        return withUserSent.map((message) =>
          message.id === assistantId ? { ...message, status: "sent" as const } : message,
        );
      });
      setStatus("sent");
    } catch (caught) {
      if (!mountedRef.current) return;
      if (controller.signal.aborted) {
        setStatus("stopped");
      } else {
        setMessages((current) => {
          const hasPartial = current.some((message) => message.id === assistantId);
          return hasPartial
            ? current.map((message) =>
                message.id === optimisticId
                  ? { ...message, status: "sent" as const }
                  : message.id === assistantId
                    ? { ...message, status: "error" as const }
                    : message,
              )
            : current.filter((message) => message.id !== optimisticId);
        });
        setStatus("idle");
        setError(caught instanceof Error ? caught.message : "The message could not be sent.");
      }
    } finally {
      if (mountedRef.current) setLoading(false);
      if (abortRef.current === controller) abortRef.current = null;
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  function retry() {
    if (lastSent) void send(lastSent);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send();
  }

  function clearError() {
    setError(null);
  }

  return {
    messages,
    input,
    setInput,
    isLoading,
    status,
    error,
    send,
    stop,
    retry,
    submit,
    clearError,
  };
}
