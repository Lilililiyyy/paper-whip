import { useEffect, useRef, useState } from "react";
import { delta, errorMessage, fileName, native, request } from "./api";
import type { Dashboard } from "./api";
import { BookOpen, FileText, Save } from "./icons";
import { Feedback, Spinner } from "./shared";
import "./history.css";

type Revision = {
  oid: string; at: string; files: string[]; words: number; images: number; tables: number;
  baseline: boolean; note: string;
};
type Page = { snapshots: Revision[]; before: string | null };

function SnapshotEntry({ revision, documentId }: { revision: Revision; documentId: string }) {
  const [selected, setSelected] = useState(revision.files[0]);
  const [path, setPath] = useState("");
  const [pending, setPending] = useState("");
  const [saved, setSaved] = useState(revision.note);
  const [note, setNote] = useState(revision.note);
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState({ text: "", error: false });
  const headers = { "X-Paper-Whip-Document": documentId };
  const base = "/api/snapshots/" + revision.oid;

  async function saveNote() {
    setPending("note");
    setNotice({ text: "", error: false });
    try {
      const result = await request<{ note: string }>(base + "/note", "PUT", { note }, undefined, headers);
      setSaved(result.note);
      setEditing(false);
    } catch (error) { setNotice({ text: errorMessage(error), error: true }); }
    finally { setPending(""); }
  }

  async function exportCopy() {
    setPending("export");
    setNotice({ text: "", error: false });
    try {
      const stamp = revision.at.slice(0, 19).replace(/[-:]/g, "").replace("T", "_");
      const name = fileName(selected).replace(/\.docx$/i, "") + "_恢复_" + stamp + ".docx";
      const target = native ? await native.invoke<string | null>("save_docx", { name }) : path.trim();
      if (!target) return;
      await request(base + "/export", "POST", { file: selected, path: target }, undefined, headers);
      setNotice({ text: "副本已保存到 " + target, error: false });
    } catch (error) { setNotice({ text: errorMessage(error), error: true }); }
    finally { setPending(""); }
  }

  return <li>
    <div className="split">
      <time dateTime={revision.at}>{revision.at.slice(0, 19).replace("T", " ")}</time>
      <button type="button" className="text-button" disabled={!!pending}
        onClick={() => { setNote(saved); setEditing(!editing); }}>{editing ? "取消" : saved ? "编辑备注" : "添加备注"}</button>
    </div>
    {editing ? <form className="revision-row" onSubmit={event => { event.preventDefault(); void saveNote(); }}>
      <input aria-label="快照备注" maxLength={120} value={note} disabled={!!pending}
        onChange={event => setNote(event.target.value)} placeholder="如 初稿提交前" />
      <button className="secondary" disabled={!!pending}>{pending === "note" && <Spinner />}保存备注</button>
    </form> : saved && <strong>{saved}</strong>}
    <div className="revision-stats">{revision.baseline ? "起始快照" : <>
      <span>{delta(revision.words)} 字</span><span>{delta(revision.images)} 张图</span><span>{delta(revision.tables)} 个表</span>
    </>}</div>
    {selected ? <>
      {!native && <input aria-label="另存为副本的完整路径" value={path} onChange={event => setPath(event.target.value)}
        placeholder="另存为 D:/恢复/历史副本.docx" />}
      <div className="revision-row">
        {revision.files.length === 1 ? <span><FileText size={15} />{selected}</span> :
          <select aria-label="要恢复的章节文件" value={selected} disabled={!!pending} onChange={event => setSelected(event.target.value)}>
            {revision.files.map(file => <option key={file} value={file}>{file}</option>)}
          </select>}
        <button type="button" className="secondary" disabled={!!pending || (!native && !path.trim())} onClick={() => void exportCopy()}>
          {pending === "export" ? <Spinner /> : <Save size={15} />}另存副本
        </button>
      </div>
    </> : <p>此版本没有稿件，请查看较早的版本。</p>}
    <Feedback text={notice.text} error={notice.error} />
  </li>;
}

function HistoryDrawer({ documentId, folder, close }: { documentId: string; folder: boolean; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [rows, setRows] = useState<Revision[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(true);
  const [retry, setRetry] = useState(0);
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    const abort = new AbortController();
    const query = cursor ? "?before=" + cursor : "";
    setPending(true);
    setError("");
    request<Page>("/api/snapshots" + query, "GET", undefined, abort.signal, { "X-Paper-Whip-Document": documentId })
      .then(page => {
        if (abort.signal.aborted) return;
        setRows(previous => cursor ? [...previous, ...page.snapshots] : page.snapshots);
        setNext(page.before);
      }).catch((reason: unknown) => { if (!abort.signal.aborted) setError(errorMessage(reason)); })
      .finally(() => { if (!abort.signal.aborted) setPending(false); });
    return () => abort.abort();
  }, [documentId, cursor, retry]);

  return <dialog className="history-drawer" ref={dialog} aria-labelledby="history-title" onClose={close}>
    <header>
      <div className="split"><h2 id="history-title">历史版本</h2>
        <button className="secondary" type="button" onClick={() => dialog.current?.close()}>关闭</button></div>
      <p>每次变化都与上一份快照比较。另存只创建新文件，保留当前原稿。{folder && "请把恢复的章节存到论文文件夹外。"}</p>
    </header>
    <ol>{rows.map(revision => <SnapshotEntry key={revision.oid} documentId={documentId} revision={revision} />)}</ol>
    {!pending && !error && !rows.length && <p className="empty">暂无历史版本。可在「进度与日报」点「立即快照」。</p>}
    <Feedback text={error} error />
    {pending ? <p className="rule-loading" role="status"><Spinner />正在读取本机快照…</p>
      : error ? <button type="button" className="secondary" onClick={() => setRetry(value => value + 1)}>重新读取</button>
        : next && <button type="button" className="secondary" onClick={() => setCursor(next)}>加载更早的版本</button>}
  </dialog>;
}

export function SnapshotHistory({ dashboard }: { dashboard: Dashboard | null }) {
  const [open, setOpen] = useState<string | null>(null);
  const documentId = dashboard?.document_id;
  return <>
    <button type="button" className="secondary" disabled={!documentId} onClick={() => setOpen(documentId ?? null)}>
      <BookOpen size={17} />历史版本
    </button>
    {open && open === documentId && <HistoryDrawer documentId={open} folder={!!dashboard?.directory_mode} close={() => setOpen(null)} />}
  </>;
}

export function NewDraft({ dashboard, onContinue }: { dashboard: Dashboard | null; onContinue: () => void }) {
  const source = dashboard?.directory_mode ? null : dashboard?.paper_file;
  const [found, setFound] = useState<{ source: string; suggestion: string | null } | null>(null);
  const [ignored, setIgnored] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!source) return;
    const abort = new AbortController();
    function check() {
      if (document.hidden) return;
      request<{ source: string; suggestion: string | null }>("/api/tracking/new-draft", "GET", undefined, abort.signal)
        .then(value => { if (!abort.signal.aborted) setFound(value); })
        .catch(() => { /* Suggestions should be silent when the directory is unavailable. */ });
    }
    check();
    const timer = window.setInterval(check, 60000);
    window.addEventListener("focus", check);
    return () => { abort.abort(); window.clearInterval(timer); window.removeEventListener("focus", check); };
  }, [source]);

  const suggestion = found?.suggestion;
  if (!suggestion || found?.source !== source || ignored === suggestion) return null;
  async function follow() {
    setPending(true);
    setError("");
    try {
      await request("/api/settings", "PUT", { paper_file: suggestion, continue_from: source });
      setFound(null);
      onContinue();
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setPending(false); }
  }

  return <aside className="new-draft">
    <div>发现可能的新版本 <strong>{fileName(suggestion)}</strong>
      <p>确认是另存的版本后，可继续沿用当前计划、热力图和历史快照。</p>
      <Feedback text={error} error /></div>
    <div className="horizontal-actions">
      <button type="button" disabled={pending} className="text-button" onClick={() => setIgnored(suggestion)}>忽略</button>
      <button type="button" disabled={pending} className="secondary" onClick={() => void follow()}>{pending && <Spinner />}续接新稿</button>
    </div>
  </aside>;
}
