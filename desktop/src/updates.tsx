import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { errorMessage, request } from "./api";
import { ArrowUpRight, Sparkles } from "./icons";
import { Feedback, Spinner } from "./shared";
import "./updates.css";

type UpdateState = {
  current: string; latest: string | null; automatic: boolean; attempted_on: string | null;
  available: boolean; failed: boolean;
};
type Action = "read" | "daily" | "manual" | "toggle" | "releases" | "feedback";
const dismissedKey = "paper-whip.updates.dismissed";

export function Updates() {
  const [state, setState] = useState<UpdateState | null>(null);
  const [busy, setBusy] = useState<Action | null>(null);
  const [error, setError] = useState("");
  const [dismissed, setDismissed] = useState(() => {
    try { return sessionStorage.getItem(dismissedKey); } catch { return null; }
  });
  const active = useRef<AbortController | null>(null);

  const run = useCallback(async (action: Action, enable?: boolean) => {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    const signal = controller.signal;
    setBusy(action);
    setError("");
    try {
      if (action === "releases" || action === "feedback") {
        await request("/api/updates/open", "POST", { page: action }, signal);
        return;
      }
      const checking = action === "manual" || action === "daily";
      const result = await request<UpdateState>(
        checking ? "/api/updates/check" : "/api/updates",
        checking ? "POST" : action === "toggle" ? "PUT" : "GET",
        action === "read" ? undefined : { automatic: enable ?? action === "daily" }, signal,
      );
      if (!signal.aborted) setState(result);
    } catch (e) {
      if (!signal.aborted) setError(errorMessage(e));
    } finally {
      if (!signal.aborted) setBusy(null);
      if (active.current === controller) active.current = null;
    }
  }, []);

  useEffect(() => {
    void run("read");
    return () => { active.current?.abort(); active.current = null; };
  }, [run]);

  useEffect(() => {
    if (!state?.automatic) return;
    // The local service enforces the daily limit across windows, restarts and failed requests.
    void run("daily");
    const timer = window.setInterval(() => void run("daily"), 60 * 60 * 1000);
    return () => window.clearInterval(timer);
  }, [run, state?.automatic]);

  function dismiss(version: string) {
    setDismissed(version);
    try { sessionStorage.setItem(dismissedKey, version); } catch { /* In-memory dismissal is sufficient. */ }
  }

  const shell = document.querySelector(".workspace-shell");
  const notice = state?.available && state.latest !== dismissed ? state.latest : null;
  return <section className="panel form-stack updates-panel" aria-labelledby="updates-heading">
    <header className="panel-head"><h2 id="updates-heading"><Sparkles size={19} />更新与反馈</h2>
      <p>{state && <>当前版本 v{state.current}。 </>}仅向 GitHub Releases 查询正式版本号，由你选择是否下载。</p>
    </header>
    {state && <label className="check">
      <input type="checkbox" checked={busy === "toggle" ? !state.automatic : state.automatic} disabled={Boolean(busy)}
        onChange={(event) => void run("toggle", event.target.checked)} />
      每天自动检查一次更新，勾选后立即保存
    </label>}
    <div className="horizontal-actions">
      <button className="secondary" type="button" disabled={Boolean(busy)} onClick={() => void run("manual")}>
        {(busy === "manual" || busy === "daily") && <Spinner />}检查更新
      </button>
      <button className="text-button" type="button" disabled={Boolean(busy)} onClick={() => void run("releases")}>
        GitHub 发布页<ArrowUpRight size={15} />
      </button>
      <button className="text-button" type="button" disabled={Boolean(busy)} onClick={() => void run("feedback")}>
        问题反馈与建议<ArrowUpRight size={15} />
      </button>
    </div>
    {state?.attempted_on && <p className="hint" role="status">
      {state.attempted_on}　{state.failed ? "暂未取得版本信息，可手动重试。"
        : state.available ? "发现新版 v" + state.latest + "，请在发布页查看。"
        : "未发现更新的正式版本。"}
    </p>}
    <Feedback text={error} error />
    {notice && shell && createPortal(<aside className="updates-tip" role="status">
      <div className="horizontal-actions"><Sparkles size={17} /><strong>发现新版 v{notice}</strong>
        <button type="button" className="text-button" disabled={Boolean(busy)} onClick={() => void run("releases")}>查看发布页<ArrowUpRight size={15} /></button>
        <button type="button" className="text-button" onClick={() => dismiss(notice)}>稍后</button>
      </div>
      <Feedback text={error} error />
    </aside>, shell)}
  </section>;
}
