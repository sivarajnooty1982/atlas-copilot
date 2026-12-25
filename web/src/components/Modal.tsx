import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

import { Button } from "./Button";

export interface ModalProps {
  open: boolean;
  title: string;
  description?: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}

export function Modal({
  open,
  title,
  description,
  onClose,
  children,
  footer,
}: ModalProps) {
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    closeButton.current?.focus();

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        aria-describedby={description ? "modal-description" : undefined}
        aria-labelledby="modal-title"
        aria-modal="true"
        className="modal-panel"
        role="dialog"
      >
        <header className="modal-header">
          <div>
            <p className="eyebrow">ATLAS COPILOT</p>
            <h2 id="modal-title">{title}</h2>
            {description && (
              <p className="modal-description" id="modal-description">
                {description}
              </p>
            )}
          </div>
          <Button
            aria-label="Close dialog"
            className="icon-button"
            icon={<X size={18} />}
            onClick={onClose}
            ref={closeButton}
            variant="quiet"
          />
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="modal-footer">{footer}</footer>}
      </section>
    </div>
  );
}