import type { HTMLAttributes, ReactNode } from "react";

export interface MessageBubbleProps extends HTMLAttributes<HTMLDivElement> {
  author: "agent" | "copilot";
  label: string;
  children: ReactNode;
}

export function MessageBubble({
  author,
  label,
  children,
  className = "",
  ...props
}: MessageBubbleProps) {
  return (
    <div
      className={`message message-${author} ${className}`.trim()}
      {...props}
    >
      <span className="message-label">{label}</span>
      <div className="message-content">{children}</div>
    </div>
  );
}