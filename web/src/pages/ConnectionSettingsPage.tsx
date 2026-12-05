import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, CircuitBoard, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import type { AiStatsPayload, ConnectionCheck, ConnectionSource, FeedSourceStatusPayload } from "../api/types";
import "../styles/connections.css";

const groups = [
  { id: "market", name: "시세 조회" },
  { id: "intel", name: "거시 지표와 뉴스" },
  { id: "ai", name: "외부 AI" },
] as const;

const engines = [
  { name: "상황실 판단 엔진", work: "시세·발언·첩보를 교차 검증하고 세 가지 시나리오를 산출해요. 외부 AI 없이도 작동해요.", modules: ["core/research/situation_room.py", "core/research/cross_market.py"] },
  { name: "장 상태·시점 정렬", work: "개장·휴장을 판단하고 여러 시장의 자료를 같은 기준 시점으로 맞춰요.", modules: ["core/markets/sessions.py", "core/markets/time_sync.py"] },
  { name: "감찰관실 채점", work: "만기 시나리오의 확률을 실제 결과와 비교하고 판단과 결재 기록을 보존해요.", modules: ["core/research/inspectorate.py", "storage/situation_store.py"] },
  { name: "자료 수집·연결 대체", work: "공개 시세와 뉴스를 정규화하고, 가능한 경우 예비 출처나 저장된 자료로 넘어가요.", modules: ["ui/situation_vm.py", "adapters/sources.py", "adapters/macro/feeds.py"] },
] as const;

const statusLabel: Record<ConnectionCheck["status"], string> = {
  ok: "응답 확인", unconfigured: "미설정", denied: "접근 거절", no_data: "자료 확인 안 됨", error: "연결 확인 실패",
};

const collectionStates: Readonly<Record<string, readonly [string, string]>> = {
  ok: ["정상", "pill-bull"], cached: ["저장 자료", "pill-muted"], fallback: ["예비 출처", "pill-warn"],
  seed: ["예시", "pill-warn"], delayed: ["지연", "pill-warn"], circuit_open: ["일시 차단", "pill-bear"],
  refresh_failed: ["갱신 실패", "pill-bear"], error: ["수집 실패", "pill-bear"], unavailable: ["자료 없음", "pill-muted"],
};

const checkedTime = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", dateStyle: "short", timeStyle: "medium", hourCycle: "h23",
});

type CheckState = ConnectionCheck | "checking" | "failed";

function ConnectionRow({ source, result, onCheck }: { source: ConnectionSource; result?: CheckState; onCheck: (id: string) => void }) {
  const outcome = typeof result === "object" ? result : null;
  const status = outcome?.status ?? (result === "failed" ? "error" : source.configured ? "idle" : "unconfigured");
  const label = result === "checking" ? "확인 중…" : status === "idle" ? "미확인" : statusLabel[status];

  return (
    <li className="connection-row">
      <div className="connection-description">
        <h3>{source.name}</h3>
        <p>{source.role}</p>
        <dl className="connection-paths">
          <div><dt>연결 주소</dt><dd><code>{source.target}</code></dd></div>
          <div><dt>수집 모듈</dt><dd><code>{source.module}</code></dd></div>
        </dl>
      </div>
      <div className="connection-action">
        <p className="connection-state" data-state={status} role="status">
          <span aria-hidden="true" />{label}
        </p>
        <button type="button" className="btn" disabled={!source.configured || result === "checking"} onClick={() => onCheck(source.id)} aria-label={`${source.name} 연결 확인`}>
          연결 확인
        </button>
      </div>
      {outcome || result === "failed" || !source.configured ? (
        <div className="connection-result">
          <p>{outcome?.message ?? (result === "failed" ? "점검 결과를 불러오지 못했어요. 다시 확인해 주세요." : `${source.setting}${source.id === "baze" ? "와 BAZE_API_BASE" : ""} 설정이 필요해요.`)}</p>
          {outcome && <small><time dateTime={outcome.checked_at}>{checkedTime.format(new Date(outcome.checked_at))} 한국 시간</time>{outcome.elapsed_ms !== null && ` · ${outcome.elapsed_ms.toLocaleString("ko-KR")}ms`}</small>}
        </div>
      ) : null}
    </li>
  );
}

function EngineRegistry({ ai, hasAiConnection, market }: { ai?: AiStatsPayload; hasAiConnection: boolean; market?: FeedSourceStatusPayload }) {
  return (
    <section className="connection-engines" aria-labelledby="engines-title">
      <h2 id="engines-title" tabIndex={-1}><CircuitBoard size={21} aria-hidden="true" /> 사용 중인 엔진과 모듈</h2>
      <div className="connection-engine-notes">
        <div><strong>현재 관제 시세 출처</strong><p>{market?.name ?? "아직 불러오지 못했어요."}</p>{market?.message && <p>{market.message}</p>}</div>
        <div><strong>외부 AI 경로</strong><p>{!ai ? "연결 정보를 불러오면 모델을 표시해요." : !hasAiConnection ? "외부 AI 미설정 · 내장 규칙 사용" : ai.budget_exhausted ? "오늘 호출 한도에 도달해 내장 규칙을 사용해요." : "AI 요청 시 BAZE를 사용하고, 사용할 수 없으면 내장 규칙으로 넘어가요."}</p>
          {ai && hasAiConnection && <p>빠른 해독 <code>{ai.fast_model}</code><br />심층 분석 <code>{ai.reasoning_model}</code></p>}
        </div>
      </div>
      <dl className="connection-engine-list">
        {engines.map((engine) => (
          <div key={engine.name}>
            <dt>{engine.name}</dt>
            <dd>{engine.work}<div>{engine.modules.map((module) => <code key={module}>{module}</code>)}</div></dd>
          </div>
        ))}
      </dl>
      <details className="connection-internal">
        <summary>앱 내부 API 경로</summary>
        <dl>
          <div><dt>관제 자료 조회</dt><dd><code>GET /api/situation</code></dd></div>
          <div><dt>시세·뉴스 갱신</dt><dd><code>POST /api/situation/refresh</code></dd></div>
          <div><dt>참모 문답</dt><dd><code>POST /api/situation/ask</code></dd></div>
          <div><dt>연결 목록과 점검</dt><dd><code>GET /api/settings/connections</code><br /><code>POST /api/settings/connections/check</code></dd></div>
        </dl>
      </details>
    </section>
  );
}

function CollectionStatus({ sources, ai }: { sources?: FeedSourceStatusPayload[]; ai?: AiStatsPayload }) {
  return (
    <section className="connection-collection" aria-labelledby="collection-title" data-testid="source-status-strip">
      <h2 id="collection-title">외부 연결 상태</h2>
      <p>마지막 자료 수집 결과예요. 아래 ‘외부 연결 확인’의 테스트 결과와는 별도예요.</p>
      <ul>
        {sources?.map((source) => {
          const [label, tone] = collectionStates[source.status] ?? ["상태 미확인", "pill-muted"];
          return (
            <li key={`${source.kind}-${source.name}`} title={`${source.message} (최근 정상: ${source.last_ok_at})`}>
              <span>{source.status === "delayed" ? source.name.replace(/\s*\(지연\)$/, "") : source.name}</span>
              <span className={`pill ${tone}`}>{label}</span>
            </li>
          );
        })}
        {ai && <li title={`캐시 적중 ${ai.cache_hits}회`}>
          <span>{ai.configured ? "AI 일일 사용" : "AI 사용 모드"}</span>
          <span className={`pill ${ai.budget_exhausted ? "pill-warn" : "pill-muted"}`}>{ai.configured ? `${ai.daily_used}/${ai.daily_limit}회` : "내장 규칙 전용"}</span>
        </li>}
      </ul>
    </section>
  );
}

export function ConnectionSettingsPage() {
  const connections = useQuery({ queryKey: ["connections"], queryFn: api.getConnections });
  const situation = useQuery({ queryKey: ["situation"], queryFn: api.getSituation });
  const [checks, setChecks] = useState<Record<string, CheckState>>({});
  const market = situation.isError ? undefined : situation.data?.source_statuses?.find(({ kind }) => kind === "market");
  const collected = situation.data?.source_statuses;
  const usage = situation.data?.ai_stats ?? connections.data?.ai;
  const sources = connections.data?.sources ?? [];
  const available = sources.filter(({ configured }) => configured);
  const busy = Object.values(checks).some((state) => state === "checking");

  async function check(id: string) {
    setChecks((current) => ({ ...current, [id]: "checking" }));
    const outcome = await api.checkConnection(id).catch(() => "failed" as const);
    setChecks((current) => ({ ...current, [id]: outcome }));
  }

  return (
    <div className="connection-desk">
      <header className="connection-heading">
        <div>
          <h1>API 연결 설정</h1>
          <p>어디서 자료를 받고 어떤 엔진이 판단하는지 확인해요.</p>
          <a href="#engines-title">엔진과 모듈 보기</a>
        </div>
        <span><ShieldCheck size={17} aria-hidden="true" /> 읽기 전용 · 키 비공개</span>
      </header>

      {(Boolean(collected?.length) || usage) && <CollectionStatus sources={collected} ai={usage} />}

      <section aria-labelledby="external-title">
        <div className="connection-toolbar">
          <div>
            <h2 id="external-title"><Activity size={20} aria-hidden="true" /> 외부 연결 확인</h2>
            <p>테스트 조회로 응답만 확인해요. 주문이나 AI 답변 생성은 하지 않아요.</p>
          </div>
          {available.length > 0 && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void Promise.all(available.map(({ id }) => check(id)))}>설정된 연결 모두 확인</button>}
        </div>

        {connections.isPending ? <p className="connection-empty" role="status">연결 목록을 불러오는 중이에요…</p> : null}
        {connections.isError && !connections.data ? <div className="connection-empty"><p role="status">연결 목록을 불러오지 못했어요.</p><button type="button" className="btn" disabled={connections.isFetching} onClick={() => void connections.refetch()}>다시 불러오기</button></div> : null}
        {groups.map((group) => {
          const entries = sources.filter(({ group: category }) => category === group.id);
          return entries.length > 0 ? (
            <div className="connection-group" key={group.id}>
              <p className="connection-group-label">{group.name}</p>
              <ul>{entries.map((source) => <ConnectionRow key={source.id} source={source} result={checks[source.id]} onCheck={(id) => void check(id)} />)}</ul>
            </div>
          ) : null;
        })}
      </section>

      <EngineRegistry ai={connections.data?.ai} hasAiConnection={sources.some(({ id, configured }) => id === "baze" && configured)} market={market} />
    </div>
  );
}
