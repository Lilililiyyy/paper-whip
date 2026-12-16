import { useEffect, useState } from "react";
import { errorMessage, native, request } from "./api";
import type { Dashboard, Presentation, ProductionDay } from "./api";

export function usePresentation(dashboard: Dashboard | null, refresh: () => Promise<void>) {
  const display = dashboard?.status?.presentation ?? { privacy: false, sound: "off", quiet: false };
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");
  async function update(patch: Partial<Presentation>) {
    setWaiting(true);
    setError("");
    try {
      await request("/api/presentation", "PUT", { ...display, ...patch });
      await refresh();
    } catch { setError("切换失败，请检查本机连接。"); }
    finally { setWaiting(false); }
  }
  return { display, update, waiting, error };
}

export function PrivacyButton({ controls }: { controls: ReturnType<typeof usePresentation> }) {
  const { display: { privacy }, update, waiting } = controls;
  const label = privacy ? "退出录屏隐私模式" : "开启录屏隐私模式";
  return <button className="privacy-switch" type="button" title={label} aria-label={label}
    aria-pressed={privacy} disabled={waiting} onClick={() => void update({ privacy: !privacy })}>
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden>
      <path d="M2 12 Q12 -3 22 12 Q12 27 2 12Z" /><circle cx="12" cy="12" r="3" />
      {privacy && <path d="M3 3 L21 21" />}
    </svg>
  </button>;
}

type History = { days: ProductionDay[]; document_id: string; quote: string };
export function useWriting(dashboard: Dashboard | null, active = true) {
  const [history, setHistory] = useState<History | null>(null);
  const [error, setError] = useState(false);
  const id = dashboard?.document_id;
  useEffect(() => {
    if (!active || !id) return;
    const controller = new AbortController();
    setError(false);
    request<History>("/api/progress/history?days=91", "GET", undefined, controller.signal)
      .then(result => { if (!controller.signal.aborted && result.document_id === id) setHistory(result); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [id, active, dashboard?.date, dashboard?.last_snapshot, dashboard?.goal.target, dashboard?.goal.deadline,
    dashboard?.production?.metrics.images.target, dashboard?.production?.metrics.tables.target, dashboard?.activity_revision]);
  return { data: !error && history?.document_id === id ? history : null, error };
}

export function progressStats(days: ProductionDay[], overall?: number | null) {
  const effective = (day: ProductionDay) => day.words > 0 || day.images > 0 || day.tables > 0;
  let streak = 0, longest = 0, net = 0, best = 0;
  for (const day of days) {
    streak = effective(day) ? streak + 1 : 0;
    longest = Math.max(longest, streak);
    net += day.words;
    best = Math.max(best, day.words);
  }
  const badges = [1000, 5000, 10000].filter(goal => net >= goal).map(goal => `净增 ${goal.toLocaleString()} 字`);
  if (longest >= 7) badges.push("连续写作 7 天");
  if (overall === 1) badges.push("初稿目标达成");
  return { streak, best, net, badges, active: days.filter(effective).length };
}

export async function saveBlob(name: string, blob: Blob) {
  if (native) return native.invoke<boolean>("save_export", { name, bytes: Array.from(new Uint8Array(await blob.arrayBuffer())) });
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(blob);
  anchor.download = name;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(anchor.href), 5000);
  return true;
}

export function PhraseSettings() {
  const [message, setMessage] = useState("");
  async function transfer(file?: File, reset = false) {
    try {
      if (file || reset) {
        if (file && file.size > 100000) throw Error("语录包不能超过 100 KB。");
        const body = file ? JSON.parse((await file.text()).replace(/^\uFEFF/, "")) : {};
        await request("/api/phrases", "PUT", body);
        setMessage(reset ? "已恢复内置语录。" : "已导入，下一条提醒开始使用。");
      } else {
        const data = await request<{ custom: Record<string, string[]>; example: Record<string, string[]> }>("/api/phrases");
        const value = Object.values(data.custom).some(list => list.length > 0) ? data.custom : data.example;
        const saved = await saveBlob("小皮鞭语录.json", new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
        setMessage(saved ? "已导出语录包。" : "");
      }
    } catch (e) { setMessage(e instanceof SyntaxError ? "请选择有效的 JSON 语录包。" : errorMessage(e)); }
  }
  return <section className="panel phrase-panel">
    <h2 id="phrase-heading">本地语录包</h2>
    <p className="muted">可导出当前语录作为模板。导入后替换自定义语录，留空的情景沿用所选性格。战报只用内置语录。</p>
    <div className="horizontal-actions">
      <label className="secondary file-picker">导入语录<input type="file" accept=".json" onChange={event => {
        const file = event.target.files?.[0];
        if (file) void transfer(file);
        event.target.value = "";
      }} /></label>
      <button type="button" className="secondary" onClick={() => void transfer()}>导出语录</button>
      <button type="button" className="text-button" onClick={() => void transfer(undefined, true)}>恢复内置语录</button>
    </div>
    {message && <p role="status">{message}</p>}
  </section>;
}
