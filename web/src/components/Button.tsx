import type { ComponentPropsWithRef, ReactNode } from "react";

export type ButtonVariant = "primary" | "secondary" | "quiet" | "danger";

export interface ButtonProps extends ComponentPropsWithRef<"button"> {
  variant?: ButtonVariant;
  icon?: ReactNode;
}

const variantClasses: Record<ButtonVariant, string> = {
  primary: "button-primary",
  secondary: "button-secondary",
  quiet: "button-quiet",
  danger: "button-danger",
};

export function Button({
  variant = "primary",
  icon,
  className = "",
  type = "button",
  ref,
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      className={`button ${variantClasses[variant]} ${className}`.trim()}
      ref={ref}
      type={type}
      {...props}
    >
      {icon}
      {children}
    </button>
  );
}