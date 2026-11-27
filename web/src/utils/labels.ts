export const STRATEGY_LABELS: Record<string, string> = {
  buy_and_hold: "단순 매수 보유 (Buy & Hold)",
  sma_cross: "이동평균 교차 (SMA Cross)",
  donchian_breakout: "돈치안 돌파 (Donchian)",
  rsi_mean_reversion: "RSI 평균회귀",
};

export const STRATEGY_BEGINNER_TIPS: Record<string, string> = {
  buy_and_hold: "처음에 한 번 사서 끝까지 들고 있는 기본 비교용 전략이에요. 다른 전략이 단순 보유보다 나은지 가늠할 때 씁니다.",
  sma_cross: "최근 짧은 평균 가격이 긴 평균 가격을 뚫고 올라갈 때 사고, 반대로 내려가면 팝니다. 추세를 따라가는 대표 입문 전략이에요.",
  donchian_breakout: "최근 일정 기간의 최고가를 뚫을 때 사고, 최근 최저가가 무너지면 팝니다. 큰 상승 흐름을 잡을 때 자주 씁니다.",
  rsi_mean_reversion: "가격이 단기간에 너무 많이 떨어졌을 때(과매도) 사서, 과하게 올랐을 때(과매수) 파는 되돌림 전략이에요.",
};

export function strategyTitle(id: string | undefined | null): string {
  if (!id) return "-";
  return STRATEGY_LABELS[id] ?? id;
}

export function strategyBeginnerTip(id: string | undefined | null): string {
  if (!id) return "";
  return STRATEGY_BEGINNER_TIPS[id] ?? "";
}

export const TIMEFRAME_LABELS: Record<string, string> = {
  "1m": "1분봉",
  "5m": "5분봉",
  "15m": "15분봉",
  "1h": "1시간봉",
  "4h": "4시간봉",
  "1d": "일봉",
};

export function timeframeLabel(tf: string | undefined | null): string {
  if (!tf) return "-";
  return TIMEFRAME_LABELS[tf] ?? tf;
}

export const DECISION_LABELS: Record<string, string> = {
  WAIT: "지켜보기 (관망)",
  NO_TRADE: "이번엔 매매 안 함",
  BUY: "매수 검토",
  SELL: "매도 검토",
  HOLD: "보유 유지",
  SELECT_STRATEGY: "전략 실행 선택",
};

export function decisionLabel(kind: string | undefined | null): string {
  if (!kind) return "-";
  return DECISION_LABELS[kind.toUpperCase()] ?? kind;
}

export const DOMAIN_LABELS: Record<string, string> = {
  liquidity: "금리 · 유동성",
  diplomacy: "외교 · 국제 정세",
  news: "뉴스 · 공시",
  market: "시장 흐름",
};

export function domainLabel(domain: string | undefined | null): string {
  if (!domain) return "-";
  return DOMAIN_LABELS[domain.toLowerCase()] ?? domain;
}

export const BLIND_OUTCOME_LABELS: Record<string, string> = {
  PENDING: "공개 대기 중",
  UP: "상승",
  DOWN: "하락",
  FLAT: "횡보 (비슷함)",
};

export function blindOutcomeLabel(outcome: string | undefined | null): string {
  if (!outcome) return "공개 대기 중";
  return BLIND_OUTCOME_LABELS[outcome.toUpperCase()] ?? outcome;
}

export const BLIND_PHASE_LABELS: Record<string, string> = {
  initial: "시작 준비 중",
  awaiting_prediction: "1단계 · 아래에서 확률 입력 후 잠그기",
  prediction_locked: "2단계 · 예측 잠금 완료! '1봉 공개'를 누르세요",
  completed: "이번 구간 훈련 완료",
};

export function blindPhaseLabel(phase: string | undefined | null): string {
  if (!phase) return "시작 준비 중";
  return BLIND_PHASE_LABELS[phase] ?? phase;
}

export const MODE_LABELS: Record<string, string> = {
  rule_only: "규칙 기반 전용",
  hybrid: "규칙 + AI 검수",
  ai_advisory: "AI 참고 + 위험한도 강제",
};

export function modeLabel(mode: string | undefined | null): string {
  if (!mode) return "-";
  return MODE_LABELS[mode] ?? mode;
}

export function healthStatusLabel(status: unknown): string {
  const s = String(status ?? "OK").trim().toUpperCase();
  if (s === "OK" || s === "HEALTHY") return "정상";
  if (s === "DEGRADED" || s === "STALE" || s === "FALLBACK") return "주의 (대기 모드)";
  if (s === "DOWN" || s === "ERROR") return "연결 끊김";
  return String(status ?? "-");
}

export function dataOriginFriendly(originLabel: unknown): string {
  const s = String(originLabel ?? "");
  if (s.includes("DEMO")) return "연습용 가상 시세";
  if (s.includes("SNAPSHOT")) return "저장한 과거 시세";
  if (s.includes("LIVE")) return "실시간 참고 시세";
  return s || "연습용 시세";
}

export function formatUsdt(value: unknown, digits = 2): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value ?? "-");
  return `${num.toLocaleString("ko-KR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  })} USDT`;
}

export function formatNum(value: unknown, digits = 2): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value ?? "-");
  return num.toLocaleString("ko-KR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  });
}

export function formatUtcShort(ms: number | string | undefined): string {
  const n = Number(ms);
  if (!Number.isFinite(n) || n <= 0) return "-";
  const d = new Date(n);
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${y}-${m}-${day} ${hh}:${mm}`;
}
