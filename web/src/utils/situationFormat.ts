export function formatMarketPrice(value: number | null | undefined, unit?: string): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "-";
  const digits = unit === "KRW" ? 0 : unit === "PTS" || unit === "PCT" || Math.abs(value) >= 10 ? 2 : 4;
  const price = value.toLocaleString("ko-KR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  if (unit === "KRW") return `${price}원`;
  if (unit === "PTS") return `${price}p`;
  if (unit === "PCT") return `${price}%`;
  if (unit === "USDT") return `${price} USDT`;
  return `$${price}`;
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
