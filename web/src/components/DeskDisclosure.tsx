import { useState, type ReactNode } from "react";
import { ChevronDown, type LucideIcon } from "lucide-react";
import "../styles/phase16.css";

const seoul = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
export const deskNumber = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 4 });
export const deskPercent = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 2, signDisplay: "exceptZero" });

export function DeskTime({ value }: { value: string }) {
  return <time dateTime={value}>{seoul.format(new Date(value))}</time>;
}

export function DeskDisclosure({ title, description, icon: Icon, children }: { title: string; description: string; icon: LucideIcon; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <details className="ops-resource desk-disclosure" onToggle={(ev) => setOpen(ev.currentTarget.open)}>
    <summary><Icon size={20} aria-hidden="true" /><span><strong>{title}</strong><small>{description}</small></span>
      <ChevronDown size={18} className="ops-disclosure-icon" aria-hidden="true" /></summary>
    {open && <div className="desk-body">{children}</div>}
  </details>;
}
