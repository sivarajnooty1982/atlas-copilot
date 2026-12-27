import { LoaderCircle, Send } from "lucide-react";

import type { useChat } from "../hooks/useChat";
import { Button } from "./Button";
import { MessageBubble } from "./MessageBubble";

interface ChatPanelProps {
  chat: ReturnType<typeof useChat>;
}

export function ChatPanel({ chat }: ChatPanelProps) {
  return (
    <section className="chat-panel" aria-label="Atlas chat">
      <div className="chat-heading">
        <div>
          <p className="eyebrow">ATLAS COPILOT</p>
          <h2>Chat</h2>
        </div>
        {chat.isLoading && (
          <span className="chat-loading" role="status">
            <LoaderCircle aria-hidden="true" className="spin" size={14} />
            {chat.status === "streaming" ? "Streaming" : "Thinking"}
          </span>
        )}
        {!chat.isLoading && chat.status === "sent" && (
          <span className="chat-status" role="status">Complete</span>
        )}
        {!chat.isLoading && chat.status === "stopped" && (
          <span className="chat-status" role="status">Stopped</span>
        )}
      </div>

      <div className="chat-messages" aria-live="polite">
        {chat.messages.length === 0 ? (
          <p className="chat-empty">Ask Atlas about a ticket or support pattern.</p>
        ) : (
          chat.messages.map((message) => (
            <MessageBubble
              author={message.role === "assistant" ? "copilot" : "agent"}
              label={message.role === "assistant" ? "ATLAS" : "YOU"}
              key={message.id}
              className={message.status === "sending" ? "message-sending" : ""}
            >
              {message.content}
              {message.traces && message.traces.length > 0 && (
                <details className="agent-trace">
                  <summary>Agent trace ({message.traces.length} steps)</summary>
                  <ol>
                    {message.traces.map((trace) => (
                      <li key={`${trace.step}-${trace.action}`}>
                        <strong>Step {trace.step}</strong>
                        <span>{trace.thought}</span>
                        <code>{trace.action}({trace.action_input})</code>
                        <span>{trace.observation}</span>
                        <small>Cost ${trace.estimated_cost.toFixed(4)}</small>
                      </li>
                    ))}
                  </ol>
                </details>
              )}
              {message.sources && message.sources.length > 0 && (
                <div className="chat-sources" aria-label="Answer sources">
                  {message.sources.map((source) => (
                    <a
                      href={`/documents?source=${encodeURIComponent(source.source)}`}
                      key={source.index}
                      title={source.excerpt}
                    >
                      [{source.index}] {source.title}
                    </a>
                  ))}
                </div>
              )}
            </MessageBubble>
          ))
        )}
      </div>

      {chat.error && (
        <div className="chat-error" role="alert">
          <span>{chat.error}</span>
          <button type="button" onClick={chat.clearError}>Dismiss</button>
          <button type="button" onClick={chat.retry}>Retry</button>
        </div>
      )}

      <form className="chat-form" onSubmit={chat.submit}>
        <label className="sr-only" htmlFor="chat-input">Message</label>
        <input
          id="chat-input"
          value={chat.input}
          onChange={(event) => chat.setInput(event.target.value)}
          placeholder="Ask Atlas..."
          disabled={chat.isLoading}
        />
        {chat.isLoading ? (
          <Button
            aria-label="Stop response"
            onClick={chat.stop}
            variant="danger"
            type="button"
          >
            Stop
          </Button>
        ) : (
          <Button
            aria-label="Send message"
            disabled={!chat.input.trim()}
            icon={<Send aria-hidden="true" size={16} />}
            type="submit"
          >
            Send
          </Button>
        )}
      </form>
    </section>
  );
}
