import { useEffect, useRef, useState } from "react";
import { errorMessage, fileName, native, request } from "./api";
import type { Dashboard } from "./api";
import { BookOpen, Check, FileText, FolderOpen, Shield, Sparkles } from "./icons";
import { Feedback, Spinner } from "./shared";
import "./onboarding.css";

type Options = {
  revision: number;
  demo_available: boolean;
  persona: string;
  presets: { id: string; name: string; examples: string }[];
};
type Result = { document_id: string; paper_file: string; demo: boolean; warnings: string[] };
const skippedKey = "paper-whip.onboarding.skipped";
const steps = ["选择稿件", "学科模板", "写作目标"];

function shouldOpen() {
  try { return localStorage.getItem(skippedKey) !== "true"; }
  catch { return true; }
}

function afterDays(day: string, days: number) {
  const value = new Date(day + "T00:00:00Z");
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}

export function Onboarding({ dashboard, onComplete }: { dashboard: Dashboard; onComplete: () => void }) {
  const [open, setOpen] = useState(() => !dashboard.paper_file && !dashboard.directory_mode && shouldOpen());
  const [result, setResult] = useState<Result | null>(null);
  const [openedDemo, setOpenedDemo] = useState(false);
  const [error, setError] = useState("");

  async function openDemo() {
    try {
      await request("/api/onboarding/open-demo", "POST");
      setOpenedDemo(true);
      setError("");
    } catch (e) { setError(errorMessage(e)); }
  }

  if (result && result.document_id === dashboard.document_id) {
    return <aside className="welcome-bar" role="status">
      <Check size={19} />
      <div>
        <strong>已开始跟踪，试着修改几行并按 Ctrl + S 保存。</strong>
        {result.demo && <p title={result.paper_file}>示例副本已保存到 {error ? result.paper_file : "文档 / 论文小皮鞭 / " + fileName(result.paper_file)}</p>}
        {result.warnings.map((message) => <p key={message}>{message}</p>)}
        <Feedback text={error} error />
      </div>
      {result.demo && !openedDemo && <button type="button" className="primary" onClick={() => void openDemo()}>打开样稿</button>}
      <button type="button" className="text-button" onClick={() => setResult(null)}>知道了</button>
    </aside>;
  }
  if (open) return <Wizard dashboard={dashboard} onSkip={() => {
    try { localStorage.setItem(skippedKey, "true"); } catch { /* Skip for this session. */ }
    setOpen(false);
  }} onSaved={(saved) => {
    setOpen(false);
    setOpenedDemo(false);
    setError("");
    setResult(saved);
    onComplete();
  }} />;
  if (dashboard.paper_file || dashboard.directory_mode) return null;
  return <div className="welcome-bar"><BookOpen size={19} /><div>用自己的稿件或示例副本，三步设好写作目标。</div>
    <button type="button" className="text-button" onClick={() => setOpen(true)}>重新打开引导</button>
  </div>;
}

function Wizard({ dashboard, onSkip, onSaved }: {
  dashboard: Dashboard; onSkip: () => void; onSaved: (result: Result) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const [options, setOptions] = useState<Options | null>(null);
  const [retry, setRetry] = useState(0);
  const [step, setStep] = useState(0);
  const [demo, setDemo] = useState(false);
  const [path, setPath] = useState("");
  const [preset, setPreset] = useState("general");
  const [words, setWords] = useState("30000");
  const [deadline, setDeadline] = useState(() => afterDays(dashboard.date, 30));
  const [persona, setPersona] = useState("温和鼓励");
  const [outline, setOutline] = useState(false);
  const [supervise, setSupervise] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    return () => modal.close();
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    setError("");
    request<Options>("/api/onboarding", "GET", undefined, abort.signal).then((data) => {
      if (abort.signal.aborted) return;
      setOptions(data);
      setPersona(data.persona);
    }).catch((e) => { if (!abort.signal.aborted) setError(errorMessage(e)); });
    return () => abort.abort();
  }, [retry]);

  useEffect(() => { title.current?.focus(); }, [step, options]);

  function advance(next: number) {
    setError("");
    setStep(next);
  }

  function selectSource(sample: boolean) {
    if (sample !== demo) {
      setDemo(sample);
      setWords(sample ? "1780" : "30000");
      setDeadline(afterDays(dashboard.date, sample ? 4 : 30));
      setOutline(sample);
    }
    advance(1);
  }

  async function pick() {
    setError("");
    setPending(true);
    try {
      const selected = await native?.invoke<string | null>("pick_docx");
      if (selected) {
        setPath(selected);
        selectSource(false);
      }
    } catch (e) { setError(errorMessage(e)); }
    finally { setPending(false); }
  }

  async function finish() {
    if (!options || pending) return;
    setError("");
    setPending(true);
    try {
      const result = await request<Result>("/api/onboarding", "POST", {
        revision: options.revision, demo, paper_file: demo ? null : path.trim(),
        preset, target_words: Number(words), deadline, persona, import_outline: outline,
      });
      if (supervise) {
        try {
          await request("/api/control/supervision", "POST", { enabled: true }, undefined,
            { "X-Paper-Whip-Document": result.document_id });
        } catch (e) { result.warnings.push("监督暂未开启。" + errorMessage(e)); }
      }
      try { await native?.invoke("show_island"); }
      catch { result.warnings.push("可在系统托盘菜单中显示悬浮栏。"); }
      onSaved(result);
    } catch (e) { setError(errorMessage(e)); }
    finally { setPending(false); }
  }

  return <dialog className="welcome" ref={dialog} aria-labelledby="welcome-title" onCancel={(event) => {
    event.preventDefault();
    if (!pending) onSkip();
  }}>
    <div className="welcome-head">
      <span className="chapter-bookmark"><BookOpen size={21} /></span>
      <ol>{steps.map((label, index) => <li key={label} aria-current={index === step ? "step" : undefined}>
        <span>{index < step ? <Check size={13} /> : index + 1}</span>{label}
      </li>)}</ol>
      <button className="text-button" type="button" disabled={pending} onClick={onSkip}>跳过引导</button>
    </div>
    {!options ? <div className="form-stack">
      {error ? <><Feedback text={error} error /><button className="secondary" type="button" onClick={() => setRetry(retry + 1)}>重试</button></>
        : <p><Spinner /> 正在读取本机设置</p>}
    </div> : <form onSubmit={(event) => {
      event.preventDefault();
      if (pending) return;
      if (step === 0 && path.trim()) selectSource(false);
      if (step === 1) advance(2);
      if (step === 2) void finish();
    }}>
      <fieldset disabled={pending} className="form-stack">
        <h1 className="workbench-title" ref={title} id="welcome-title" tabIndex={-1}>
          {["从一份稿件开始", "你常用哪些研究工具？", "给这份稿件定个目标"][step]}
        </h1>
        {step === 0 && <>
          <p>每次保存 .docx 后，小皮鞭会在本机记录字数、图片和表格的变化。</p>
          {native ? <button className="welcome-source" type="button" onClick={() => void pick()}>
            <FolderOpen size={22} /><span>选择 Word / WPS 稿件<small>{fileName(path) || "选择保存在本机的 .docx 文件"}</small></span><span>→</span>
          </button> : <div className="welcome-path">
            <label>Word / WPS 文件路径<input value={path} onChange={(e) => setPath(e.target.value)} placeholder="D:/论文/毕业论文.docx" /></label>
            <button className="primary" disabled={!path.trim()} type="submit">选择稿件</button>
          </div>}
          <button className="welcome-source" type="button" disabled={!options.demo_available} onClick={() => selectSource(true)}>
            <Sparkles size={22} /><span>用示例稿试玩<small>{options.demo_available ? "完成后在「文档 / 论文小皮鞭」创建副本，随便改几行试试。" : "未找到随包示例稿，请选择自己的稿件。"}</small></span><span>→</span>
          </button>
          <p className="welcome-note"><Shield size={16} />快照包含完整稿件，保存在本机。ActivityWatch 可能已随桌面端启动，独立记录应用和窗口标题。</p>
        </>}
        {step === 1 && <>
          <p className="welcome-note"><FileText size={16} />{demo ? "公园可达性分析 · 示例副本" : fileName(path)}</p>
          {options.presets.length ? <>
            <p>模板决定监督时如何归类应用。各学科均包含写作、文献与办公、数据分析、浏览器和摸鱼。</p>
            <div className="welcome-presets">{options.presets.map(({ id, name, examples }) =>
              <label key={id}>
                <input type="radio" name="preset" checked={preset === id} onChange={() => setPreset(id)} />
                <strong>{name}</strong><small>{examples}</small>
              </label>)}</div>
          </> : <p>检测到已保存的自定义分类或规则，已为你保留。你可以在「设置 → 活动分类」继续编辑。</p>}
        </>}
        {step === 2 && <>
          <p className="welcome-note"><FileText size={16} />{demo ? "公园可达性分析 · 示例副本，默认目标含 6 张图片和 6 个表格" : fileName(path)}</p>
          <div className="fields triple welcome-goals">
            <label>总目标字数<input type="number" required min={1} max={2000000} step={1} value={words} onChange={(e) => setWords(e.target.value)} /></label>
            <label>总截止日<input type="date" required min={dashboard.date} value={deadline} onChange={(e) => setDeadline(e.target.value)} /></label>
            <label>提醒语气<select value={persona} onChange={(e) => setPersona(e.target.value)}>
              {["温和鼓励", "严厉导师", "毒舌督工"].map((name) => <option key={name}>{name}</option>)}
            </select></label>
          </div>
          <label className="check"><input type="checkbox" checked={outline} onChange={(e) => setOutline(e.target.checked)} />
            <span>从稿件标题导入大纲，平均分配各章目标<small>若已有写作计划，将保留原来的章节和目标。之后可在写作台调整。</small></span>
          </label>
          <label className="check"><input type="checkbox" checked={supervise} onChange={(e) => setSupervise(e.target.checked)} />
            <span>现在开启监督和提醒<small>仅控制小皮鞭汇总监督时段内的活动和发送提醒。ActivityWatch 可能已在本机运行，需在其托盘菜单中单独退出。</small></span>
          </label>
        </>}
        <Feedback text={error} error />
        {step > 0 && <div className="split welcome-actions">
          <button type="button" className="text-button" onClick={() => advance(step - 1)}>← 上一步</button>
          <button className="primary" type="submit">{pending && <Spinner />}{step === 1 ? "下一步" : pending ? "正在记录起点…" : "完成并显示悬浮栏"}</button>
        </div>}
      </fieldset>
    </form>}
  </dialog>;
}
