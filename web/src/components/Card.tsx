import type { HTMLAttributes } from "react";

export interface CardProps extends HTMLAttributes<HTMLElement> {
  as?: "article" | "section" | "div";
}

export function Card({
  as: Element = "section",
  className = "",
  ...props
}: CardProps) {
  return <Element className={`surface ${className}`.trim()} {...props} />;
}