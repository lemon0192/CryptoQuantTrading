import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Landmark, Languages, PlusCircle, ShieldCheck, Trash2 } from "lucide-react";
import { ApiClientError, api } from "../api/client";
import type { SituationIntelItemPayload } from "../api/types";
import { KoreaDisclosures } from "../components/KoreaOpeningDesk";
import {
  getOnDeviceTranslationAvailability,
  type OnDeviceTranslationAvailability,
  translateEnglishSummaryToKorean,
} from "../utils/onDeviceTranslation";
import { directionPillClass, trustTierPillClass } from "../utils/situationFormat";

type TierFilter = "all" | "tier1_official" | "tier2_credible" | "tier3_rumor";
type DomainFilter = "all" | "liquidity" | "diplomacy" | "policy" | "market";
type IntelTranslationState = {
  translatedText?: string;
  error?: string;
  isLoading?: boolean;
  isDownloading?: boolean;
  progress?: number;
  isVisible?: boolean;
};

function isEnglishSummary(text: string): boolean {
  const latinLetters = (text.match(/\p{Script=Latin}/gu) ?? []).length;
  const hangulLetters = (text.match(/\p{Script=Hangul}/gu) ?? []).length;
  return latinLetters >= 24 && latinLetters > hangulLetters * 2;
}

export function IntelVerificationPage() {
  const queryClient = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["situation"],
    queryFn: api.getSituation,
  });

  const [itemType, setItemType] = useState<"official_remark" | "market_news" | "field_intel">(
    "official_remark",
  );
  const [speakerName, setSpeakerName] = useState("");
  const [speakerRole, setSpeakerRole] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [rawText, setRawText] = useState("");
  const [useAi, setUseAi] = useState(true);
  const [formError, setFormError] = useState("");

  const [tierFilter, setTierFilter] = useState<TierFilter>("all");
  const [domainFilter, setDomainFilter] = useState<DomainFilter>("all");
  const [translationAvailability, setTranslationAvailability] =
    useState<OnDeviceTranslationAvailability | "checking">("checking");
  const [translations, setTranslations] = useState<Record<string, IntelTranslationState>>({});
  const [translatingId, setTranslatingId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void getOnDeviceTranslationAvailability().then((availability) => {
      if (active) setTranslationAvailability(availability);
    });
    return () => {
      active = false;
    };
  }, []);

  const translateItem = (item: SituationIntelItemPayload) => {
    const itemId = item.intel_id;
    const current = translations[itemId];
    if (current?.translatedText) {
      setTranslations((previous) => ({
        ...previous,
        [itemId]: { ...previous[itemId], isVisible: !current.isVisible },
      }));
      return;
    }
    if (translatingId) return;

    setTranslatingId(itemId);
    setTranslations((previous) => ({
      ...previous,
      [itemId]: { isLoading: true },
    }));
    void translateEnglishSummaryToKorean(item.surface_summary, (progress) => {
      setTranslations((previous) => ({
        ...previous,
        [itemId]: { isLoading: true, isDownloading: true, progress },
      }));
    })
      .then((translatedText) => {
        setTranslations((previous) => ({
          ...previous,
          [itemId]: { translatedText, isVisible: true },
        }));
      })
      .catch((error: unknown) => {
        const errorMessage = error instanceof Error ? error.message : "";
        const isUnsupported = /NotSupportedError|unable to create translator|source and target language/i.test(
          errorMessage,
        );
        setTranslations((previous) => ({
          ...previous,
          [itemId]: {
            error: isUnsupported
              ? "번역 모델을 아직 시작하지 못했어요. 잠시 후 다시 눌러 주세요."
              : "기기 내 번역을 완료하지 못했어요. 네트워크 연결을 확인한 뒤 다시 시도해 주세요.",
          },
        }));
      })
      .finally(() => setTranslatingId(null));
  };

  const submitMutation = useMutation({
    mutationFn: api.submitSituationIntel,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
      setRawText("");
      setSpeakerName("");
      setSpeakerRole("");
      setSourceName("");
      setFormError("");
    },
    onError: (err: unknown) => {
      if (err instanceof ApiClientError) {
        setFormError(err.detail || err.message);
      } else {
        setFormError("AI 요청을 완료하지 못했어요. 입력하신 문장은 그대로 유지되었으니 다시 시도해 주세요.");
      }
    },
  });

  const deleteMutation = useMutation({
    mutationFn: api.deleteSituationIntel,
    onSuccess: (updated) => {
      queryClient.setQueryData(["situation"], updated);
    },
  });

  const handleSubmit = (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!rawText.trim()) {
      setFormError("분석할 발언 원문이나 첩보 내용을 한 문장 이상 입력해 주세요.");
      return;
    }
    setFormError("");
    submitMutation.mutate({
      raw_text: rawText,
      item_type: itemType,
      speaker_name: speakerName,
      speaker_role: speakerRole,
      source_name: sourceName,
      use_ai: useAi,
    });
  };

  const fillOfficialSample = () => {
    setItemType("official_remark");
    setSpeakerName("미 연준 부의장 (예시)");
    setSpeakerRole("통화정책 심포지엄 연설");
    setSourceName("연준 공개 연설문 (예시)");
    setRawText(
      "실물 경제의 자금 조달 부담을 고려할 때 과도한 긴축 기조를 오래 유지하기보다 유동성 완충 장치를 점검할 시점입니다.",
    );
    setFormError("");
  };

  const fillRumorSample = () => {
    setItemType("field_intel");
    setSpeakerName("익명 시장 소식통 (예시)");
    setSpeakerRole("비공식 전언");
    setSourceName("사설 메신저 루머 (예시)");
    setRawText(
      "대형 수탁 기관 한 곳이 주말 사이 대규모 현물 매도를 준비 중이라는 미확인 카더라 소문이 돌고 있습니다.",
    );
    setFormError("");
  };

  if (isLoading && !data) {
    return (
      <div className="panel">
        <p className="desk-prose">제3·4·5본부 발언 해독 및 방첩 검증 기록을 불러오고 있어요.</p>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="status-banner error">
        <strong>첩보 검증실 데이터를 불러오지 못했어요. 다시 시도해 주세요.</strong>
      </div>
    );
  }

  const allItems = data.brief.desk4_all_intel;
  const d5 = data.brief.desk5_verification;

  const tier1Count = allItems.filter((i) => i.trust_tier === "tier1_official").length;
  const tier2Count = allItems.filter((i) => i.trust_tier === "tier2_credible").length;
  const tier3Count = allItems.filter((i) => i.trust_tier === "tier3_rumor").length;
  const allTierCount = tier1Count + tier2Count + tier3Count;

  const filteredItems = allItems.filter((item: SituationIntelItemPayload) => {
    if (tierFilter !== "all" && item.trust_tier !== tierFilter) return false;
    if (domainFilter !== "all" && item.domain !== domainFilter) return false;
    return true;
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">제3·4·5본부 · 공직자 발언 해독 및 첩보 검증실</h1>
          <p className="page-desc">
            고위 공직자 발언의 행간 속뜻을 해독하고, 모든 소식에 출처 등급을 매겨 미확인 루머를 격리한 뒤 실제 차트 거래량과 교차 대조합니다.
          </p>
        </div>
        <div className="intel-tier-overview" role="group" aria-label={`첩보 등급 분포, 전체 ${allTierCount}건`}>
          <div
            className="intel-tier-track"
            role="img"
            aria-label={`1급 공식 ${tier1Count}건, 2급 유력 ${tier2Count}건, 3급 루머 ${tier3Count}건`}
          >
            <span className="intel-tier-segment tier1" style={{ width: `${allTierCount ? tier1Count / allTierCount * 100 : 0}%` }} />
            <span className="intel-tier-segment tier2" style={{ width: `${allTierCount ? tier2Count / allTierCount * 100 : 0}%` }} />
            <span className="intel-tier-segment tier3" style={{ width: `${allTierCount ? tier3Count / allTierCount * 100 : 0}%` }} />
          </div>
          <ul className="intel-tier-legend">
            <li><i className="tier1" aria-hidden="true" /><span>공식</span><strong>{tier1Count}</strong></li>
            <li><i className="tier2" aria-hidden="true" /><span>유력</span><strong>{tier2Count}</strong></li>
            <li><i className="tier3" aria-hidden="true" /><span>루머</span><strong>{tier3Count}</strong></li>
          </ul>
        </div>
      </div>

      <KoreaDisclosures key={data.symbol} selected={data.symbol} />

      {/* Desk 5 Cross-Check Banner */}
      <div className="panel" style={{ border: "2px solid var(--accent)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldCheck size={17} style={{ color: "var(--accent)" }} aria-hidden="true" />
            <strong style={{ fontSize: "0.94rem" }}>
              제5본부 현재 교차검증 판정: {d5.pattern_title}
            </strong>
          </div>
          <span className="pill pill-accent">{d5.alignment_status}</span>
        </div>
        <p className="desk-prose" style={{ marginTop: 6 }}>
          {d5.summary_verdict}
        </p>
        <details className="intel-details intel-crosscheck-details">
          <summary>세부 검증 설명 <ChevronDown size={14} aria-hidden="true" /></summary>
          <p className="desk-prose">{d5.detail_explanation}</p>
        </details>
      </div>

      <div className="grid-2-asymmetric">
        {/* Left: Intake & Subtext Decoder Form */}
        <section className="panel" aria-label="신규 발언 및 현장 첩보 접수창">
          <div className="panel-header">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Landmark size={16} style={{ color: "var(--brass)" }} aria-hidden="true" />
              <h2 className="panel-title">신규 발언 · 현장 첩보 접수</h2>
            </div>
            <span className="pill pill-muted num">
              {data.ai_enabled
                ? data.ai_stats
                  ? `AI 해독관 (${data.ai_stats.daily_used}/${data.ai_stats.daily_limit})`
                  : "AI 해독관 가동"
                : "규칙 해독 가동"}
            </span>
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-sm" onClick={fillOfficialSample}>
              예시 채우기: 완화적 공직자 발언
            </button>
            <button type="button" className="btn btn-sm" onClick={fillRumorSample}>
              예시 채우기: 미확인 시장 첩보
            </button>
          </div>

          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 11 }}>
            <div className="field">
              <label htmlFor="intel-item-type">접수 정보 성격 *</label>
              <select
                id="intel-item-type"
                className="select"
                value={itemType}
                onChange={(e) =>
                  setItemType(e.target.value as "official_remark" | "market_news" | "field_intel")
                }
              >
                <option value="official_remark">고위 공직자 · 정책 당국자 발언 (제3본부)</option>
                <option value="market_news">글로벌 경제 · 시장 주요 보도 (제4본부)</option>
                <option value="field_intel">외부 입수 미확인 현장 첩보 · 소문 (3급 격리 감시)</option>
              </select>
            </div>

            <div className="field">
              <label htmlFor="intel-speaker-name">발언자 또는 주체</label>
              <input
                id="intel-speaker-name"
                className="input"
                type="text"
                placeholder="예시: 제롬 파월 미 연준 의장"
                value={speakerName}
                onChange={(e) => setSpeakerName(e.target.value)}
              />
            </div>

            <div className="grid-2">
              <div className="field">
                <label htmlFor="intel-speaker-role">직책 · 발표 자리</label>
                <input
                  id="intel-speaker-role"
                  className="input"
                  type="text"
                  placeholder="예시: FOMC 기자회견"
                  value={speakerRole}
                  onChange={(e) => setSpeakerRole(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="intel-source-name">입수 출처</label>
                <input
                  id="intel-source-name"
                  className="input"
                  type="text"
                  placeholder="예시: 연준 공식 회견문"
                  value={sourceName}
                  onChange={(e) => setSourceName(e.target.value)}
                />
              </div>
            </div>

            <div className="field">
              <label htmlFor="intel-raw-text">발언 원문 또는 첩보 내용 *</label>
              <textarea
                id="intel-raw-text"
                className="textarea"
                rows={4}
                placeholder="외부에서 접한 공직자 발언, 속보, 또는 현장 첩보 문장을 붙여넣어 주세요."
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
              />
              <span className="field-hint">
                접수 즉시 출처 신뢰 등급(1~3급)과 행간 속뜻을 해독하여 집무실 브리핑과 시나리오 확률에 반영합니다.
              </span>
            </div>

            <label
              htmlFor="intel-use-ai"
              style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.83rem", cursor: "pointer" }}
            >
              <input
                id="intel-use-ai"
                type="checkbox"
                checked={useAi}
                onChange={(e) => setUseAi(e.target.checked)}
              />
              <span>AI 수석 해독관으로 행간 맥락 정밀 판독하기</span>
            </label>

            {formError ? (
              <div className="status-banner error" role="alert">
                <span>{formError}</span>
              </div>
            ) : null}

            <button
              type="submit"
              className="btn btn-primary"
              disabled={submitMutation.isPending}
              style={{ justifyContent: "center" }}
            >
              <PlusCircle size={16} aria-hidden="true" />
              <span>
                {submitMutation.isPending ? "속뜻 해독 및 교차 대조 중..." : "상황실 접수 및 해독"}
              </span>
            </button>
          </form>
        </section>

        {/* Right: Classified Verification Ledger */}
        <section className="panel" aria-label="발언 및 첩보 검증 기록부">
          <div className="panel-header">
            <h2 className="panel-title">통합 발언 · 첩보 검증 기록부 ({filteredItems.length}건)</h2>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {(
                [
                  ["all", "전체 등급"],
                  ["tier1_official", "1급 공식"],
                  ["tier2_credible", "2급 유력"],
                  ["tier3_rumor", "3급 격리 루머"],
                ] as const
              ).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  className={`btn btn-sm ${tierFilter === val ? "btn-primary" : ""}`}
                  aria-pressed={tierFilter === val}
                  onClick={() => setTierFilter(val)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {(
              [
                ["all", "전체 분야"],
                ["liquidity", "금리 · 유동성"],
                ["policy", "정책 · 규제"],
                ["diplomacy", "외교 · 지정학"],
                ["market", "시장 · 수급"],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                className={`btn btn-sm ${domainFilter === val ? "btn-primary" : ""}`}
                aria-pressed={domainFilter === val}
                onClick={() => setDomainFilter(val)}
              >
                {label}
              </button>
            ))}
          </div>

          {filteredItems.length === 0 ? (
            <div className="status-banner" style={{ marginTop: 6 }}>
              <span>선택한 필터 조건에 해당하는 보고 항목이 없어요. 왼쪽 접수창에서 새 발언이나 첩보를 등록해 보세요.</span>
            </div>
          ) : (
            <div className="intel-list">
              {translationAvailability === "unsupported" || translationAvailability === "unavailable" ? (
                <p className="intel-translation-note" role="status">
                  {translationAvailability === "unsupported"
                    ? "현재 브라우저는 기기 내 번역을 지원하지 않아요. Translator API를 지원하는 데스크톱 브라우저에서 사용할 수 있어요."
                    : "이 브라우저에서 영어→한국어 번역 모델을 사용할 수 없어요."}
                </p>
              ) : null}
              {translationAvailability === "available" ||
              translationAvailability === "downloadable" ||
              translationAvailability === "downloading" ? (
                <p className="intel-translation-note" role="status">
                  번역은 브라우저 기기 내에서 처리해요. 첫 사용 시 번역 모델 다운로드가 필요할 수 있어요.
                </p>
              ) : null}
              {filteredItems.map((item) => {
                const tierClass =
                  item.trust_tier === "tier1_official"
                    ? "tier1"
                    : item.trust_tier === "tier2_credible"
                      ? "tier2"
                      : "tier3";
                return (
                  <article
                    key={item.intel_id}
                    className={`intel-dossier-card ${tierClass}`}
                    data-testid="intel-dossier-card"
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "flex-start",
                        gap: 8,
                        flexWrap: "wrap",
                      }}
                    >
                      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                        <span className={trustTierPillClass(item.trust_tier)}>
                          {item.trust_tier_label}
                        </span>
                        <span className="pill pill-muted">{item.domain_label}</span>
                        <span className={directionPillClass(item.direction)}>
                          {item.direction_label}
                        </span>
                        {item.is_example ? <span className="pill pill-muted">예시 사례</span> : null}
                      </div>

                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        aria-label={`${item.speaker_name} 항목 제외`}
                        onClick={() => deleteMutation.mutate(item.intel_id)}
                        disabled={deleteMutation.isPending}
                      >
                        <Trash2 size={13} aria-hidden="true" />
                        <span>제외</span>
                      </button>
                    </div>

                    <div style={{ fontSize: "0.87rem", fontWeight: 700 }}>
                      {item.speaker_name}
                      <span className="secondary" style={{ fontWeight: 500, marginLeft: 8 }}>
                        {item.speaker_role} · 출처: {item.source_name} · {item.published_at}
                      </span>
                    </div>

                    <div className="intel-summary">
                      <div className="intel-layer-label">표면 발언 · 보도 요지</div>
                      <p className="intel-layer-text">{item.surface_summary}</p>
                      {isEnglishSummary(item.surface_summary) ? (
                        translationAvailability === "available" ||
                        translationAvailability === "downloadable" ||
                        translationAvailability === "downloading" ? (
                          <div className="intel-translation-controls">
                            <button
                              type="button"
                              className="btn btn-sm"
                              aria-label={`${item.speaker_name} 한국어 번역`}
                              onClick={() => translateItem(item)}
                              disabled={translatingId !== null && translatingId !== item.intel_id}
                            >
                              <Languages size={14} aria-hidden="true" />
                              <span>
                                {translations[item.intel_id]?.isLoading
                                  ? translations[item.intel_id]?.isDownloading
                                    ? `번역 모델 받는 중 ${translations[item.intel_id]?.progress ?? 0}%`
                                    : "번역 중…"
                                  : translations[item.intel_id]?.translatedText
                                    ? translations[item.intel_id]?.isVisible
                                      ? "번역 숨기기"
                                      : "번역 보기"
                                    : "한국어 번역"}
                              </span>
                            </button>
                            {translations[item.intel_id]?.error ? (
                              <span className="intel-translation-error" role="alert">
                                {translations[item.intel_id]?.error}
                              </span>
                            ) : null}
                            {translations[item.intel_id]?.translatedText && translations[item.intel_id]?.isVisible ? (
                              <div className="intel-translation-result" lang="ko" aria-live="polite">
                                <span className="intel-layer-label">한국어 번역</span>
                                <p className="intel-layer-text">
                                  {translations[item.intel_id]?.translatedText}
                                </p>
                              </div>
                            ) : null}
                          </div>
                        ) : null
                      ) : null}
                    </div>

                    <details className="intel-details">
                      <summary>
                        해석 · 차트 대조 보기
                        <ChevronDown size={14} aria-hidden="true" />
                      </summary>
                      <div className="intel-layer-grid intel-details-content">
                        <div className="intel-layer-row">
                          <div className="intel-layer-label">판정 참고값</div>
                          <p className="intel-layer-text">
                            파급력 {item.impact_score}
                            {item.decay_pct !== undefined ? ` · 반감기 반영 ${item.decay_pct}%` : ""}
                          </p>
                        </div>
                        <div className="intel-layer-row">
                          <div className="intel-layer-label">제3본부 행간 속뜻 · 정책 배경 해독</div>
                          <p className="intel-layer-text">{item.hidden_context}</p>
                        </div>
                        <div className="intel-layer-row">
                          <div className="intel-layer-label">제5본부 차트 · 자금 흐름 대조 메모</div>
                          <p className="intel-layer-text" style={{ color: "var(--text-secondary)" }}>
                            {item.cross_check_note}
                          </p>
                        </div>
                      </div>
                    </details>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
