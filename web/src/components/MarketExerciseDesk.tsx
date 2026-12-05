import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import { ApiClientError, api } from "../api/client";
import type { Debate, ExerciseDesk, MarketExercise, MarketScore } from "../api/deskTypes";
import { deskNumber, DeskTime } from "./DeskDisclosure";
import { AnalysisSource } from "./ScheduledReportsDesk";

const exerciseKey = ["desk-exercises"] as const;

function ScoreCard({ title, score, simulated = false }: { title: string; score: MarketScore; simulated?: boolean }) {
  const scores = [["상승", score.probabilities.up], ["횡보", score.probabilities.flat], ["하락", score.probabilities.down]] as const;
  return <div className={`desk-score ${simulated ? "desk-score-hypothesis" : ""}`}>
    <h4>{title}</h4><p>{score.posture}</p>
    <div className="desk-meter" aria-hidden="true">{scores.map(([label, pct]) => <span key={label} style={{ flexGrow: pct }} />)}</div>
    <dl className="desk-score-readings">{scores.map(([label, pct]) => <div key={label}><dt>{label}</dt><dd className="num">{pct}%</dd></div>)}</dl>
    <p className="desk-note">종합 점수 <span className="num">{deskNumber.format(score.score)}</span></p>
  </div>;
}

function DebateMinutes({ debate }: { debate: Debate }) {
  return <div className="desk-minutes">
    <div className="desk-line"><AnalysisSource mode={debate.mode} /><span className="desk-note"><DeskTime value={debate.created_at} /> · 한국 시간</span></div>
    <ol>{[[debate.bull_1, debate.red_1], [debate.bull_2, debate.red_2]].map(([bull, red], index) => <li key={index}>
      <h4>{index + 1}라운드 · {index === 0 ? "근거 제시" : "반론"}</h4>
      <dl className="desk-dialogue"><div><dt>강세 참모</dt><dd>{bull}</dd></div><div><dt>레드팀</dt><dd>{red}</dd></div></dl>
    </li>)}</ol>
    <div className="desk-callout"><h4>비서실장 정리</h4><p>{debate.verdict}</p></div>
  </div>;
}

function ExerciseResult({ exercise }: { exercise: MarketExercise }) {
  const client = useQueryClient();
  const debate = useMutation({ mutationFn: () => api.startDeskDebate(exercise.id), onSuccess: (data) => {
    client.setQueryData<ExerciseDesk>(exerciseKey, (old) => old && ({ ...old, items: old.items.map((item) => item.id === data.id ? data : item) }));
  }});
  const minutes = debate.data?.debate ?? exercise.debate;
  return <article className="desk-exercise" aria-label="저장된 가정 실험 결과">
    <div className="desk-line"><h3>{exercise.title}</h3><span className="pill pill-warn">가정 실험</span></div>
    <p className="desk-note">{exercise.instrument_label} · {exercise.timeframe} · <DeskTime value={exercise.created_at} /> 실행 (한국 시간)</p>
    {exercise.known_at && <p className="desk-note">사용한 마감 시세 확인 기준: <DeskTime value={exercise.known_at} /></p>}
    {exercise.saved_observations && <p className="desk-note">저장해 둔 이전 시세로 비교했어요. 현재 시장 판단과는 구분해 주세요.</p>}
    <p className="desk-callout">{exercise.channel}</p>
    {exercise.baseline && exercise.hypothesis ? <>
      <div className="desk-compare"><ScoreCard title="관측 자료 기준" score={exercise.baseline} />
        <ScoreCard title="가정을 더한 결과" score={exercise.hypothesis} simulated /></div>
      <p className="desk-note">비중과 점수는 규칙의 비교값이에요. 실제로 일어날 확률이나 가격 예측이 아니에요.</p>
      <details className="desk-subdetails"><summary>본부별 변화 보기</summary>
        <ul className="desk-changes">{exercise.desks.map((row) => <li className="desk-line" key={row.name}>
          <div><b>{row.name}</b><p>{row.note}</p></div><b className="num">{deskNumber.format(row.baseline)} → {deskNumber.format(row.hypothesis)}</b>
        </li>)}
        <li><b>레드팀</b><p>{exercise.red_team}</p><p>{exercise.reversal}</p></li></ul>
      </details>
    </> : <p>{exercise.market_note}</p>}
    <p><b>다음 확인:</b> {exercise.watch}</p>
    <section className="desk-debate" aria-label="참모 찬반 토론">
      <div className="desk-line"><h3>참모 찬반 토론</h3>
        {minutes?.mode !== "baze_ai" && <button className="btn btn-sm" type="button" disabled={debate.isPending} onClick={() => debate.mutate()}>
          {debate.isPending ? "두 라운드의 의견을 정리하고 있어요…" : minutes ? "AI 토론 다시 요청" : "토론 시작"}
        </button>}
      </div>
      <div role="status">{debate.isPending && <p>이 화면을 열어 두면 결과를 확인할 수 있어요.</p>}</div>
      {debate.isError && <p role="alert">토론을 저장하지 못했어요. 가정 실험은 그대로 남아요.</p>}
      {minutes ? <DebateMinutes debate={minutes} /> : <p>강세 참모와 레드팀의 두 라운드, 그리고 비서실장의 정리를 기록해요.</p>}
    </section>
  </article>;
}

export function MarketExerciseDesk({ symbol, timeframe, instrumentLabel }: { symbol: string; timeframe: string; instrumentLabel: string }) {
  const client = useQueryClient();
  const [preset, setPreset] = useState("");
  const [selection, setSelection] = useState<string | null>(null);
  const query = useQuery({ queryKey: exerciseKey, queryFn: ({ signal }) => api.getDeskExercises(signal), retry: false });
  const run = useMutation({ mutationFn: api.runDeskExercise, onSuccess: (result) => {
    client.setQueryData<ExerciseDesk>(exerciseKey, (old) => old && ({ ...old, items: [result, ...old.items].slice(0, 20) }));
    setSelection(result.id);
    void client.invalidateQueries({ queryKey: ["desk-holdings"] });
  }});
  const data = query.data;
  const active = data?.items.find((item) => item.id === selection) ?? data?.items[0];
  function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    if (data?.presets.length) run.mutate({ preset: preset || data.presets[0].id, symbol, timeframe });
  }
  return <section className="panel phase16-lab" aria-labelledby="market-exercise-heading">
    <div className="desk-line"><h2 id="market-exercise-heading"><FlaskConical aria-hidden="true" size={18} /> 시장 가정 실험</h2>
      <span className="pill pill-warn">실제 브리핑과 분리</span></div>
    <p>같은 자료에 가정만 더하면 판단이 어떻게 바뀌는지 확인해요. 이 결과로 기존 브리핑이나 감찰 기록을 바꾸지 않아요.</p>
    {query.isPending && <p role="status">가정과 이전 실험을 불러오고 있어요…</p>}
    {!query.isPending && !data && <div role="alert"><p>시장 가정 실험을 불러오지 못했어요.</p><button type="button" className="btn btn-sm" onClick={() => void query.refetch()}>다시 불러오기</button></div>}
    {data && <>
      <form className="desk-form desk-lab-form" onSubmit={submit}>
        <label>실험할 가정<select name="market_assumption" className="input" value={preset || data.presets[0]?.id || ""} onChange={(event) => setPreset(event.target.value)}>
          {data.presets.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
        <div><span className="desk-note">현재 관제 대상</span><p><b>{instrumentLabel}</b> <span className="num" translate="no">{symbol} · {timeframe}</span></p></div>
        <button type="submit" className="btn btn-primary" disabled={run.isPending}>{run.isPending ? "실험 중…" : "가정 실험 실행"}</button>
      </form>
      {run.isError && <p role="alert">{run.error instanceof ApiClientError && run.error.detail ? run.error.detail : "실험을 실행하지 못했어요. 다시 시도해 주세요."}</p>}
      {active && <label className="desk-history-label">저장된 실험<select className="input" name="saved_exercise" value={active.id} onChange={(event) => setSelection(event.target.value)}>
        {data.items.map((item) => <option key={item.id} value={item.id}>{item.instrument_label} · {item.title} · {new Date(item.created_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", hour12: false })}</option>)}
      </select></label>}
      {active ? <ExerciseResult key={active.id} exercise={active} /> : <p className="desk-note">아직 저장된 실험이 없어요.</p>}
    </>}
  </section>;
}
