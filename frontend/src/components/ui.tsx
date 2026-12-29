import type { ReactNode } from "react";

export function Modal({
  title,
  subtitle,
  onClose,
  children,
  footer,
}: {
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="modal-body">
          <div className="card-head" style={{ marginBottom: 10 }}>
            <div>
              <h3 style={{ fontSize: 18, fontWeight: 800 }}>{title}</h3>
              {subtitle && <div className="card-sub">{subtitle}</div>}
            </div>
            <button className="btn btn-icon" onClick={onClose} aria-label="Закрыть">
              ✕
            </button>
          </div>
          {children}
        </div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Toast({ kind, text }: { kind: "ok" | "err"; text: string }) {
  return <div className={`toast ${kind === "err" ? "err" : ""}`}>{text}</div>;
}

export function Empty({ text }: { text: string }) {
  return <div className="empty">{text}</div>;
}

export function Progress({
  value,
  max,
  tone = "green",
}: {
  value: number;
  max: number;
  tone?: "green" | "gold" | "warn";
}) {
  const width = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return (
    <div className="bar">
      <div
        className={`bar-fill ${tone === "gold" ? "gold" : tone === "warn" ? "warn" : ""}`}
        style={{ width: `${width}%` }}
      />
    </div>
  );
}
