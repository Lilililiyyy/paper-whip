import { useEffect, useRef, useState } from "react";
import { delta, native, nativeEvents, percent, request } from "./api";
import type { Alert, Dashboard, Presentation } from "./api";
import { PrivacyButton, progressStats, usePresentation, useWriting } from "./writing";

type Sprint = { id: string; kind: "time" | "words"; started: number; baseline: number };
type Bubble = { text: string; alert?: Alert; undo?: string; milestone?: boolean };
const sprintKey = "paper-whip.sprint";
const duration = 25 * 60 * 1000;
function readSprint() {
  try {
    const sprint = JSON.parse(localStorage.getItem(sprintKey) ?? "null") as Sprint | null;
    return sprint && Number.isInteger(sprint.baseline) && Number.isFinite(sprint.started) &&
      Date.now() - sprint.started < 7 * 86400000 ? sprint : null;
  } catch { return null; }
}

let audio: AudioContext | undefined;
function sound(kind: Presentation["sound"]) {
  if (kind === "off" || !window.AudioContext) return;
  try {
    const context = audio ??= new AudioContext();
    void context.resume().catch(() => {});
    const tap = kind === "tap";
    const oscillator = context.createOscillator(), volume = context.createGain();
    const at = context.currentTime, end = at + (tap ? 0.14 : 0.55);
    oscillator.frequency.setValueAtTime(tap ? 560 : 880, at);
    oscillator.frequency.exponentialRampToValueAtTime(tap ? 290 : 1175, end);
    volume.gain.setValueAtTime(0.06, at);
    volume.gain.exponentialRampToValueAtTime(0.0001, end);
    oscillator.connect(volume).connect(context.destination);
    oscillator.start(at);
    oscillator.stop(end);
  } catch { /* Visual feedback remains available without audio. */ }
}

export function useCoach(dashboard: Dashboard | null, refresh: () => Promise<void>) {
  const controls = usePresentation(dashboard, refresh);
  const { privacy, quiet, sound: tone } = controls.display;
  const [bubble, setBubble] = useState<Bubble | null>(null);
  const [sprint, setSprint] = useState(readSprint);
  const [now, setNow] = useState(Date.now);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState("");
  const previous = useRef<{ id: string; words: number } | null>(null);
  const lastAlert = useRef<Alert["id"] | null>(null);
  const id = dashboard?.document_id;
  const total = dashboard?.stats.total ?? 0;
  const alert = dashboard?.status?.alert;
  const writing = useWriting(dashboard);
  const active = sprint && sprint.id === id ? sprint : null;
  const timed = active?.kind === "time";
  const elapsed = active ? Math.max(0, now - active.started) : 0;
  const remaining = Math.max(0, Math.ceil((duration - elapsed) / 1000));
  const progress = active ? timed ? elapsed / duration : Math.max(0, total - active.baseline) / 300 : 0;
  const label = active ? timed ? `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}` : `${Math.max(0, total - active.baseline)}字` : "";
  const display = quiet ? null : bubble;

  useEffect(() => {
    setBubble(null);
    setResult("");
  }, [privacy, quiet, id]);

  useEffect(() => {
    if (!nativeEvents) return;
    const listener = nativeEvents.listen("welcome", () => setBubble({ text: "准备好了。保存第一处修改，看看进度环吧！" }));
    return () => { void listener.then(stop => stop()).catch(() => {}); };
  }, []);

  useEffect(() => {
    if (!bubble) return;
    const timer = window.setTimeout(() => setBubble(null), bubble.alert || bubble.milestone ? 10000 : bubble.undo ? 6500 : 4200);
    return () => window.clearTimeout(timer);
  }, [bubble]);

  useEffect(() => {
    const prior = previous.current;
    if (id && prior?.id === id && total > prior.words && !quiet) {
      setBubble(current => current?.alert || current?.undo ? current : { text: `已保存，${delta(total - prior.words)} 字！` });
    }
    previous.current = id && dashboard?.last_snapshot ? { id, words: total } : null;
  }, [total, id, dashboard?.last_snapshot, quiet]);

  useEffect(() => {
    if (!id || !writing.data) return;
    const badges = progressStats(writing.data.days, dashboard?.production.overall).badges;
    if (!badges.length) return;
    const key = "paper-whip.badges." + id;
    try {
      const seen = (localStorage.getItem(key) ?? "").split("|");
      const fresh = badges.filter(badge => !seen.includes(badge));
      if (!fresh.length) return;
      localStorage.setItem(key, [...seen, ...fresh].join("|"));
      if (!quiet) setBubble({ text: `达成里程碑 · ${fresh.at(-1)}！`, milestone: true });
    } catch { /* Badges remain visible in the workspace. */ }
  }, [writing.data, id, dashboard?.production.overall, quiet]);

  useEffect(() => {
    if (!alert) {
      setBubble(current => current?.alert ? null : current);
      return;
    }
    if (alert.id === lastAlert.current || Date.now() - Date.parse(alert.at) > 60000) return;
    lastAlert.current = alert.id;
    if (quiet) return;
    setBubble({ text: alert.message, alert });
    sound(tone);
  }, [alert, tone, quiet]);

  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active]);

  function start(kind: Sprint["kind"]) {
    if (!id) return;
    const next = { kind, id, baseline: total, started: Date.now() };
    setNow(next.started);
    setSprint(next);
    setResult("");
    try { localStorage.setItem(sprintKey, JSON.stringify(next)); } catch { /* Current session only. */ }
  }

  useEffect(() => {
    if (!active || progress < 1 || !id) return;
    setSprint(null);
    try { localStorage.removeItem(sprintKey); } catch { /* Current session only. */ }
    const end = timed ? active.started + duration : Date.now();
    const body = { started: new Date(active.started).toISOString(), ended: new Date(end).toISOString(), baseline: active.baseline };
    setBusy(true);
    request<{ words: number; focus: number | null; message: string }>("/api/coach/sprint", "POST", body, undefined,
      { "X-Paper-Whip-Document": id }).then(({ words, focus, message }) => {
      if (previous.current?.id !== id) return;
      const text = `冲刺完成 · ${delta(words)} 字 · ${focus == null ? "暂无专注数据" : "专注 " + percent(focus)}`;
      setResult(text);
      setBubble({ text: text + "。" + message });
    }).catch(() => setResult("冲刺结束，暂时无法读取结算。")).finally(() => setBusy(false));
  }, [active, progress, timed, id]);

  function cancel() {
    setSprint(null);
    try { localStorage.removeItem(sprintKey); } catch { /* Current session only. */ }
    setResult("已结束冲刺，写作进度照常保留。");
  }

  async function correct() {
    if (!id || !bubble?.alert) return;
    setBusy(true);
    try {
      const result = await request<{ undo_token: string | null }>("/api/coach/research", "POST",
        { id: bubble.alert.id }, undefined, { "X-Paper-Whip-Document": id });
      setBubble({ text: "已将这项活动归为工作。", undo: result.undo_token ?? undefined });
      void refresh();
    } catch { setBubble({ text: "提醒已过期或规则有冲突，请在活动分类中调整。" }); }
    finally { setBusy(false); }
  }

  async function undo(token: string) {
    setBusy(true);
    try {
      await request("/api/activity/rules/undo", "POST", { token });
      setBubble({ text: "已撤销这次放行。" });
      void refresh();
    } catch { setBubble({ text: "规则已有变动，请到活动分类中查看。" }); }
    finally { setBusy(false); }
  }

  function openCard() {
    try { localStorage.setItem("paper-whip.show-card", String(Date.now())); } catch { /* Open the workspace. */ }
    if (native) void native.invoke("show_workspace");
    else location.assign("/workspace#progress");
  }

  const bubbleView = display && <aside className="coach-bubble" role="status" data-warning={!!display.alert}>
    <button type="button" className="coach-close" aria-label="收起提示" onClick={() => setBubble(null)}>×</button>
    <p>{display.text}</p>
    {display.alert && display.alert.severity !== "word" && <div>
      <button type="button" onClick={() => setBubble(null)}>这就回去写</button>
      {display.alert.can_correct && <button type="button" disabled={busy} onClick={() => void correct()}>冤枉，在查资料</button>}
    </div>}
    {display.undo && <button type="button" disabled={busy} onClick={() => void undo(display.undo!)}>撤销放行</button>}
    {display.milestone && <button type="button" onClick={openCard}>生成里程碑战报</button>}
  </aside>;
  const tools = <div className="coach-tools">
    <div className="coach-sprint">
      {active ? <><span>{timed ? "剩余 " + label : `${label} / 300 字`}</span>
        <button type="button" onClick={cancel}>结束冲刺</button></> :
        <><span>冲刺</span>{(["time", "words"] as const).map(kind => <button type="button" key={kind}
          disabled={!id || busy || !dashboard?.last_snapshot} onClick={() => start(kind)}>
          {kind === "time" ? "25 分钟" : "300 字"}</button>)}</>}
    </div>
    {result && <p>{result}</p>}
    <div className="coach-switches">
      <PrivacyButton controls={controls} />
      <select aria-label="提醒音效" value={tone} disabled={controls.waiting} onChange={event => {
        const next = event.target.value as Presentation["sound"];
        if (!quiet) sound(next);
        void controls.update({ sound: next });
      }}>
        <option value="off">静音</option><option value="tap">木鱼</option><option value="chime">轻铃</option>
      </select>
      <button type="button" disabled={controls.waiting} aria-pressed={quiet} onClick={() => void controls.update({ quiet: !quiet })}>
        {quiet ? "恢复提醒" : "免打扰"}
      </button>
    </div>
    {controls.error && <p>{controls.error}</p>}
  </div>;
  return { bubbleView, tools, privacy, warning: !!display?.alert, label, progress: active ? Math.min(1, progress) : null };
}
