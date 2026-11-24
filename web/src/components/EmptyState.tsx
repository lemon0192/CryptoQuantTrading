import type { ReactNode } from "react";

interface EmptyStateProps {
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({ title, description, action }: EmptyStateProps) {
  return (
    <div className="empty-box" role="status">
      <div style={{ fontWeight: 700, fontSize: "1rem" }}>{title}</div>
      <div style={{ color: "var(--text-secondary)", fontSize: "0.88rem", maxWidth: "46ch" }}>
        {description}
      </div>
      {action ? <div style={{ marginTop: 6 }}>{action}</div> : null}
    </div>
  );
}
