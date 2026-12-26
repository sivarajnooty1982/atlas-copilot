import { useEffect, useRef, useState, type FormEvent } from "react";

import type { ChatMessage } from "../types";

export type ChatSender = (content: string) => Promise<string>;

const createId = () =>
  globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;

const defaultSender: ChatSender = async (content) =>
  `I’m ready to help with “${content}”. The Atlas API will be connected in the next step.`;

export function useChat(sender: ChatSender = defaultSender) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isLoading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  async function send(content = input) {
    const trimmed = content.trim();
    if (!trimmed || isLoading) return;

    const optimisticId = createId();
    setError(null);
    setInput("");
    setLoading(true);
    setMessages((current) => [
      ...current,
      { id: optimisticId, role: "user", content: trimmed, status: "sending" },
    ]);

    try {
      const reply = await sender(trimmed);
      if (!mountedRef.current) return;

      setMessages((current) => [
        ...current.map((message) =>
          message.id === optimisticId
            ? { ...message, status: "sent" as const }
            : message,
        ),
        { id: createId(), role: "assistant", content: reply, status: "sent" },
      ]);
    } catch (caught) {
      if (!mountedRef.current) return;

      setMessages((current) =>
        current.filter((message) => message.id !== optimisticId),
      );
      setError(caught instanceof Error ? caught.message : "The message could not be sent.");
    } finally {
      if (mountedRef.current) setLoading(false);
    }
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
    error,
    send,
    submit,
    clearError,
  };
}
