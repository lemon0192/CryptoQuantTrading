export function formatUsdPrice(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "-";
  }
  const abs = Math.abs(value);
  const digits = abs >= 1000 ? 2 : abs >= 10 ? 2 : 4;
  return `$${value.toLocaleString("ko-KR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

export function postureToneClass(level: number): "bull" | "warn" | "bear" {
  if (level >= 4) return "bull";
  if (level === 3) return "warn";
  return "bear";
}

export function directionPillClass(direction: string): string {
  if (direction === "bullish") return "pill pill-bull";
  if (direction === "bearish") return "pill pill-bear";
  return "pill pill-muted";
}

export function trustTierPillClass(tier: string): string {
  if (tier === "tier1_official") return "pill pill-brass";
  if (tier === "tier2_credible") return "pill pill-accent";
  return "pill pill-warn";
}

export function alertSeverityPillClass(level: string): string {
  if (level === "경계") return "pill pill-bear";
  if (level === "주의") return "pill pill-warn";
  if (level === "관심") return "pill pill-accent";
  return "pill pill-bull";
}
