import type { HTMLAttributes } from "react";

export type BadgeTone = "neutral" | "green" | "amber" | "red" | "blue";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
}

export function Badge({
  tone = "neutral",
  className = "",
  ...props
}: BadgeProps) {
  return (
    <span className={`badge badge-${tone} ${className}`.trim()} {...props} />
  );
}