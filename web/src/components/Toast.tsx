import { CircleCheck, CircleX, X } from "lucide-react";

import { Button } from "./Button";

export interface ToastProps {
  tone?: "success" | "error";
  message: string;
  onDismiss: () => void;
}

export function Toast({
  tone = "success",
  message,
  onDismiss,
}: ToastProps) {
  const Icon = tone === "success" ? CircleCheck : CircleX;

  return (
    <div
      className={`toast toast-${tone}`}
      role={tone === "error" ? "alert" : "status"}
      aria-live={tone === "error" ? "assertive" : "polite"}
    >
      <Icon aria-hidden="true" size={19} />
      <span>{message}</span>
      <Button
        aria-label="Dismiss notification"
        className="toast-dismiss"
        icon={<X size={16} />}
        onClick={onDismiss}
        variant="quiet"
      />
    </div>
  );
}