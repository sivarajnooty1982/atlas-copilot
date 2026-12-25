import type { HTMLAttributes } from "react";

export interface SkeletonProps extends HTMLAttributes<HTMLDivElement> {
  width?: string;
  height?: string;
  rounded?: "sm" | "md" | "full";
}

const roundedClasses = {
  sm: "skeleton-sm",
  md: "skeleton-md",
  full: "skeleton-full",
} satisfies Record<NonNullable<SkeletonProps["rounded"]>, string>;

export function Skeleton({
  width,
  height,
  rounded = "md",
  className = "",
  style,
  ...props
}: SkeletonProps) {
  return (
    <div
      aria-hidden="true"
      className={`skeleton ${roundedClasses[rounded]} ${className}`.trim()}
      style={{ width, height, ...style }}
      {...props}
    />
  );
}