export interface ChartAnnotationEdits {
  hiddenIds: string[];
  deletedIds: string[];
  priceOverrides: Record<string, number>;
}

export type ChartAnnotationEditsByContext = Record<string, ChartAnnotationEdits>;

const storageKey = "quant-trading.chart-annotation-edits.v1";

function normalizeEdits(value: unknown): ChartAnnotationEdits | null {
  if (!value || typeof value !== "object") return null;
  const row = value as Partial<ChartAnnotationEdits>;
  const priceOverrides: Record<string, number> = {};
  if (row.priceOverrides && typeof row.priceOverrides === "object") {
    for (const [id, price] of Object.entries(row.priceOverrides)) {
      if (typeof price === "number" && Number.isFinite(price) && price > 0) priceOverrides[id] = price;
    }
  }
  return {
    hiddenIds: Array.isArray(row.hiddenIds) ? row.hiddenIds.filter((id): id is string => typeof id === "string") : [],
    deletedIds: Array.isArray(row.deletedIds) ? row.deletedIds.filter((id): id is string => typeof id === "string") : [],
    priceOverrides,
  };
}

export function loadChartAnnotationEdits(): ChartAnnotationEditsByContext {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return {};
    const result: ChartAnnotationEditsByContext = {};
    for (const [context, value] of Object.entries(parsed)) {
      const edits = normalizeEdits(value);
      if (edits) result[context] = edits;
    }
    return result;
  } catch {
    return {};
  }
}

export function saveChartAnnotationEdits(value: ChartAnnotationEditsByContext): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(storageKey, JSON.stringify(value));
  } catch {
    // A blocked or full local store must not interrupt chart interaction.
  }
}

export const emptyChartAnnotationEdits: ChartAnnotationEdits = {
  hiddenIds: [],
  deletedIds: [],
  priceOverrides: {},
};
