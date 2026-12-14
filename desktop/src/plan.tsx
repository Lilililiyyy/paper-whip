import { useEffect, useId, useRef, useState } from "react";
import { ArrowDown, ArrowUp, BookOpen, CalendarDays, Check, FileText, FolderOpen, Pin, Plus, Save, SlidersHorizontal, Sparkles, Trash2 } from "./icons";
import { errorMessage, importOutline, number, request } from "./api";
import type { Chapter, Dashboard, DraftInput, OutlineTask, Plan } from "./api";
import { ChapterCounts, GoalSummary } from "./metrics";
import { Feedback, Spinner } from "./shared";

type EditablePlan = DraftInput & { chapters: Chapter[] };
const initialPlan: EditablePlan = {
  topic: "", paper_type: "硕士论文", target_words: 0, target_images: null, target_tables: null, deadline: "", notes: "", chapters: [],
};
const types = ["硕士论文", "博士论文", "中文期刊", "英文 SCI / 顶会", "其他"];
type Entry = "word" | "ai";
const maxMediaTarget = 10_000;

function optionalList(text: string, separator: RegExp) {
  return text.split(separator).map((entry) => entry.trim()).filter(Boolean);
}

function ListInput({ label, entries, onChange, multiline = false }: { label: string; entries: string[]; onChange: (items: string[]) => void; multiline?: boolean }) {
  const delimiter = multiline ? "\n" : "、";
  const formatted = entries.join(delimiter);
  const synced = useRef(formatted);
  const [draft, setDraft] = useState(formatted);
  useEffect(() => {
    if (formatted !== synced.current) {
      synced.current = formatted;
      setDraft(formatted);
    }
  }, [formatted]);

  function edit(value: string) {
    const parsed = optionalList(value, multiline ? /\r?\n/ : /[、，,]/);
    setDraft(value);
    synced.current = parsed.join(delimiter);
    onChange(parsed);
  }

  return <label>{label}{multiline
    ? <textarea rows={3} value={draft} onChange={(event) => edit(event.target.value)} />
    : <input value={draft} onChange={(event) => edit(event.target.value)} placeholder="如 引言、绪论" />}</label>;
}

function newChapter(deadline: string): Chapter {
  return { title: "", match_terms: [], target_words: 0, target_images: 0, target_tables: 0, deadline: deadline || null, points: [], tasks: [] };
}

function updateTask(plan: EditablePlan, chapterIndex: number, taskIndex: number, task: Partial<OutlineTask>): EditablePlan {
  return { ...plan, chapters: plan.chapters.map((chapter, index) => index !== chapterIndex ? chapter : {
    ...chapter, tasks: chapter.tasks.map((value, index) => index === taskIndex ? { ...value, ...task } : value),
  }) };
}

function normalized(plan: Plan): Plan {
  return {
    ...plan,
    target_images: plan.target_images ?? 0,
    target_tables: plan.target_tables ?? 0,
    chapters: plan.chapters.map((chapter) => ({
      ...chapter, target_images: chapter.target_images ?? 0, target_tables: chapter.target_tables ?? 0, tasks: chapter.tasks ?? [],
    })),
  };
}

function chapterTotals(chapters: Chapter[]) {
  return {
    words: chapters.reduce((sum, chapter) => sum + chapter.target_words, 0),
    images: chapters.reduce((sum, chapter) => sum + chapter.target_images, 0),
    tables: chapters.reduce((sum, chapter) => sum + chapter.target_tables, 0),
  };
}

function validMediaTarget(value: number | null) {
  return value === null || (Number.isSafeInteger(value) && value >= 0 && value <= maxMediaTarget);
}

function spreadBudget(plan: EditablePlan): EditablePlan {
  const size = plan.chapters.length;
  const share = (total: number, index: number) => Math.floor(total / size) + (index < total % size ? 1 : 0);
  return { ...plan, chapters: plan.chapters.map((chapter, index) => ({
    ...chapter,
    target_words: share(plan.target_words, index),
    target_images: plan.target_images === null ? chapter.target_images : share(plan.target_images, index),
    target_tables: plan.target_tables === null ? chapter.target_tables : share(plan.target_tables, index),
    deadline: chapter.deadline || plan.deadline || null,
  })) };
}

function PlanFields({ plan, update }: { plan: EditablePlan; update: (next: Partial<EditablePlan>) => void }) {
  const mediaHint = useId();
  return <div className="brief-fields">
    <label className="brief-topic">题目或研究主题<input value={plan.topic} onChange={(event) => update({ topic: event.target.value })} placeholder="如齿轮修形优化与试验验证" /></label>
    <label>论文类型<select value={plan.paper_type} onChange={(event) => update({ paper_type: event.target.value })}>
      {[...new Set([...types, plan.paper_type])].map((type) => <option key={type}>{type}</option>)}
    </select></label>
    <label>目标字数<input type="number" min="1" step="1" value={plan.target_words || ""} onChange={(event) => update({ target_words: Number(event.target.value) })} placeholder="30,000" /></label>
    <label>总截止日<input type="date" value={plan.deadline} onChange={(event) => update({ deadline: event.target.value })} /></label>
    <label>目标图片（张）<input type="number" min="0" max={maxMediaTarget} step="1" aria-describedby={mediaHint} value={plan.target_images ?? ""} onChange={(event) => update({ target_images: event.target.value === "" ? null : event.target.valueAsNumber })} /></label>
    <label>目标表格（个）<input type="number" min="0" max={maxMediaTarget} step="1" aria-describedby={mediaHint} value={plan.target_tables ?? ""} onChange={(event) => update({ target_tables: event.target.value === "" ? null : event.target.valueAsNumber })} /></label>
    <p id={mediaHint} className="hint brief-topic">图表目标留空时由 AI 建议，手动保存时按各章合计。填 0 表示不设目标。</p>
    <label className="brief-topic">研究方法与重点<span className="optional">选填</span><textarea rows={2} value={plan.notes} onChange={(event) => update({ notes: event.target.value })} /></label>
  </div>;
}

export function PlanEditor({ dashboard, onSave, onConfigure }: { dashboard: Dashboard | null; onSave: () => void; onConfigure: () => void }) {
  const [plan, setPlan] = useState<EditablePlan>(initialPlan);
  const [stored, setStored] = useState<Plan | null>(null);
  const [entry, setEntry] = useState<Entry | null>(null);
  const [editing, setEditing] = useState(false);
  const [chosen, setChosen] = useState(0);
  const [useDoc, setUseDoc] = useState(false);
  const [importName, setImportName] = useState("");
  const [warnings, setWarnings] = useState<string[]>([]);
  const [pending, setPending] = useState("loading");
  const [notice, setNotice] = useState({ message: "", error: false });
  const uploadId = useId();
  const documentId = dashboard?.document_id ?? null;
  const previousDocument = useRef(documentId);

  useEffect(() => {
    const abort = new AbortController();
    const changed = previousDocument.current !== documentId;
    const firstBindingWithDraft = changed && !previousDocument.current && documentId && (entry || editing || plan.topic);
    previousDocument.current = documentId;
    if (changed && !firstBindingWithDraft) {
      setPending("loading");
      setStored(null);
      setPlan(initialPlan);
      setEntry(null);
      setEditing(false);
      setChosen(0);
      setImportName("");
      setWarnings([]);
      setNotice({ message: "", error: false });
    }
    request<Plan | null>("/api/plan", "GET", undefined, abort.signal).then((existing) => {
      if (abort.signal.aborted || !existing) return;
      const current = normalized(existing);
      setStored(current);
      if (firstBindingWithDraft) {
        setEditing(true);
        setNotice({ message: "这份稿件已有保存的计划。可继续编辑当前草稿，或取消编辑恢复已保存版本。", error: false });
        return;
      }
      setPlan(current);
      setChosen(Math.max(0, current.chapters.findIndex((chapter) => chapter.tasks.some((task) => !task.done))));
    }).catch((error: unknown) => {
      if (!abort.signal.aborted) setNotice({ message: errorMessage(error), error: true });
    }).finally(() => { if (!abort.signal.aborted) setPending(""); });
    return () => abort.abort();
  // Existing drafts are scoped to the tracked manuscript, except while picking one for the first time.
  }, [documentId]);

  async function run(action: string, task: () => Promise<void>) {
    setNotice({ message: "", error: false });
    setPending(action);
    try { await task(); }
    catch (error) { setNotice({ message: errorMessage(error), error: true }); }
    finally { setPending(""); }
  }

  function update(next: Partial<EditablePlan>) {
    setPlan((current) => ({ ...current, ...next }));
  }

  const selected = Math.min(chosen, plan.chapters.length - 1);
  const chapter = plan.chapters[selected];
  const progress = dashboard?.chapters?.find((item) => item.title === chapter?.title);
  const nextTask = chapter?.tasks.findIndex((task) => !task.done) ?? -1;
  const guidance = chapter?.points.filter((point) => !chapter.tasks.some((task) => task.title === point)) ?? [];
  const totals = chapterTotals(plan.chapters);
  const mediaReady = validMediaTarget(plan.target_images) && validMediaTarget(plan.target_tables);
  const ready = Boolean(plan.topic.trim() && plan.deadline && Number.isSafeInteger(plan.target_words) && plan.target_words > 0 && mediaReady);
  const documentHeader = documentId ? { "X-Paper-Whip-Document": documentId } : undefined;
  const allocationReady = totals.words === plan.target_words
    && (plan.target_images === null || totals.images === plan.target_images)
    && (plan.target_tables === null || totals.tables === plan.target_tables)
    && validMediaTarget(totals.images) && validMediaTarget(totals.tables)
    && plan.chapters.length > 0 && plan.chapters.every((item) =>
    item.title.trim() && Number.isSafeInteger(item.target_words) && item.target_words > 0 && item.deadline && item.deadline <= plan.deadline
    && validMediaTarget(item.target_images) && validMediaTarget(item.target_tables) && item.tasks.every((task) => task.title.trim()));
  const savable = Boolean(ready && allocationReady && documentHeader);
  const busy = Boolean(pending);

  function changeChapter(next: Partial<Chapter>) {
    update({ chapters: plan.chapters.map((item, index) => index === selected ? { ...item, ...next } : item) });
  }

  function addChapter() {
    update({ chapters: [...plan.chapters, newChapter(plan.deadline)] });
    setChosen(plan.chapters.length);
    setEditing(true);
  }

  function moveChapter(offset: number) {
    const chapters = [...plan.chapters];
    const [item] = chapters.splice(selected, 1);
    chapters.splice(selected + offset, 0, item);
    update({ chapters });
    setChosen(selected + offset);
  }

  function deleteChapter() {
    update({ chapters: plan.chapters.filter((_, index) => index !== selected) });
    setChosen(Math.max(0, Math.min(selected, plan.chapters.length - 2)));
  }

  function openEditor() {
    setNotice({ message: "", error: false });
    setEditing(true);
  }

  function abandonEdits() {
    if (stored) setPlan(stored);
    setChosen(Math.min(chosen, Math.max(0, (stored?.chapters.length ?? 1) - 1)));
    setNotice({ message: "", error: false });
    setEditing(false);
  }

  async function readWord(file: File) {
    const extracted = await importOutline(file, documentHeader);
    if (!extracted.chapters.length) throw new Error("这份 Word 文件没有可提取的章节，请检查标题或选择另一份大纲。");
    setImportName(file.name);
    setWarnings(extracted.warnings ?? []);
    setPlan((current) => ({
      ...current,
      chapters: extracted.chapters.map((item) => ({ ...newChapter(current.deadline), ...item })),
    }));
    setChosen(0);
    setEditing(true);
    setNotice({ message: "已提取大纲。确认章节层级后，设置字数、图表和截止日。", error: false });
  }

  async function save(next: EditablePlan) {
    const totals = chapterTotals(next.chapters);
    const payload: Plan = { ...next, target_images: next.target_images ?? totals.images, target_tables: next.target_tables ?? totals.tables };
    const result = normalized(await request<Plan>("/api/plan", "PUT", payload, undefined, documentHeader));
    setPlan(result);
    setStored(result);
    onSave();
  }

  function toggleTask(index: number) {
    const next = updateTask(plan, selected, index, { done: !chapter.tasks[index].done });
    void run("task", async () => {
      setPlan(next);
      try { await save(next); }
      catch (error) { setPlan(plan); throw error; }
    });
  }

  const feedback = <Feedback text={notice.message} error={notice.error} />;
  const upload = <label htmlFor={uploadId} className="secondary file-picker">
    {pending === "import" ? <Spinner /> : <FolderOpen size={16} />}选择 Word 大纲
    <input id={uploadId} type="file" accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document" disabled={busy} onChange={(event) => {
      const file = event.currentTarget.files?.[0];
      event.currentTarget.value = "";
      if (file) void run("import", () => readWord(file));
    }} />
  </label>;

  if (pending === "loading") return <div className="loading-document"><Spinner /> 正在读取写作计划</div>;

  if (!entry && !stored && !editing) return <section className="start-document">
    <span className="chapter-bookmark"><BookOpen size={22} /></span>
    <h1>{dashboard?.paper_file ? "开始写作计划" : "先选一份 Word 稿件"}</h1>
    {!dashboard?.paper_file && <>
      <p>选好 .docx 并保存设置后，稿件快照会保存在本机。每次保存 Word，都能在这里看到文字、图片和表格的变化。</p>
      <button type="button" className="primary" onClick={onConfigure}><FolderOpen size={17} />去设置中选择稿件</button>
    </>}
    <p>{dashboard?.paper_file ? "你的论文已经有大纲了吗？" : "也可以先拟一份写作计划。"}</p>
    <div className="entry-options">
      <button type="button" onClick={() => setEntry("word")}><FileText size={20} /><span><strong>已有大纲</strong><small>导入 Word，确认章节和任务</small></span><span aria-hidden="true">→</span></button>
      <button type="button" onClick={() => setEntry("ai")}><Sparkles size={20} /><span><strong>还没有大纲</strong><small>根据主题生成草稿，也可以手动添加</small></span><span aria-hidden="true">→</span></button>
    </div>
    {feedback}
  </section>;

  if (!editing && !stored && entry === "word") return <section className="start-document">
    <button type="button" className="text-button" disabled={busy} onClick={() => setEntry(null)}>← 返回</button>
    <h1>导入 Word 大纲</h1>
    <p>选择一份 .docx 文件，在本机提取章节和下级标题。</p>
    {upload}
    {feedback}
  </section>;

  if (!editing && !stored && entry === "ai") return <section className="start-document brief-start">
    <button type="button" className="text-button" disabled={busy} onClick={() => setEntry(null)}>← 返回</button>
    <h1>建立写作计划</h1>
    <fieldset className="form-stack" disabled={busy}>
      <PlanFields plan={plan} update={update} />
      <label className="check"><input type="checkbox" checked={useDoc} disabled={!dashboard?.paper_file} onChange={(event) => setUseDoc(event.target.checked)} />参考当前稿件的章节与字数</label>
      <p className="hint">点击生成后，表单内容会发送给所选模型。</p>
      <div className="horizontal-actions"><button type="button" className="primary" disabled={!ready} onClick={() => void run("generate", async () => {
        if (useDoc && !documentHeader) throw new Error("请先选择跟踪的 Word 稿件。");
        const { chapters: _chapters, ...input } = plan;
        const generated = await request<Plan>("/api/plan/generate", "POST", { ...input, use_current_document: useDoc }, undefined, documentHeader);
        setPlan(normalized(generated));
        setChosen(0);
        setEditing(true);
        setNotice({ message: "草稿已生成。检查后保存计划。", error: false });
      })}>{pending === "generate" ? <Spinner /> : <Sparkles size={16} />}生成 AI 计划草稿</button>
        <button type="button" className="secondary" onClick={addChapter}><Plus size={16} />手动添加章节</button>
      </div>
    </fieldset>
    {feedback}
  </section>;

  return <div className="write-layout">
    <header className="page-heading write-toolbar">
      <div><p>{plan.paper_type} · {editing ? "计划草稿" : "写作计划"}</p>
        <h1 className="workbench-title">{plan.topic || "未命名论文"}</h1>
      </div>
      {!editing ? <button className="secondary" type="button" onClick={openEditor}><SlidersHorizontal size={16} />编辑计划</button>
        : <div className="horizontal-actions">
          {stored && <button className="text-button" type="button" disabled={busy} onClick={abandonEdits}>取消编辑</button>}
          <button className="primary" type="button" disabled={!savable || busy} onClick={() => void run("save", async () => {
            await save(plan);
            setEditing(false);
            setNotice({ message: "计划已保存。", error: false });
          })}>{pending === "save" ? <Spinner /> : <Save size={16} />}保存计划</button>
        </div>}
    </header>
    {feedback}
    <aside className="outline-pane" aria-label="章节大纲">
      <div className="outline-header"><BookOpen size={17} /><h2>章节大纲</h2><span>{plan.chapters.length} 章</span></div>
      {importName && <small title={importName}>{importName}</small>}
      {chapter && <select aria-label="切换章节" value={selected} disabled={busy} onChange={event => setChosen(Number(event.target.value))}>
        {plan.chapters.map((item, index) => <option key={index} value={index}>{index + 1} · {item.title || "未命名章节"}</option>)}
      </select>}
      <ol className="outline-list">
        {plan.chapters.map((item, index) => {
          const done = item.tasks.filter(task => task.done).length;
          return <li key={index}>
            <button type="button" className={selected === index ? "outline-current" : ""} aria-current={selected === index ? "true" : undefined} disabled={busy} onClick={() => setChosen(index)}>
              <span className="outline-index">{String(index + 1).padStart(2, "0")}</span>
              <span>{item.title || "未命名章节"}</span>
              {item.tasks.length > 0 && <small aria-label={`完成 ${done} 项，共 ${item.tasks.length} 项`}>
                {done === item.tasks.length ? <Check size={16} /> : `${done}/${item.tasks.length}`}
              </small>}
            </button>
          </li>;
        })}
      </ol>
      {editing && <button className="text-button outline-add" type="button" disabled={busy} onClick={addChapter}><Plus size={16} />添加章节</button>}
    </aside>

    <section className="write-page" aria-label={editing ? "编辑写作计划" : "今日写作"}>
      {editing ? <fieldset className="panel work-editor" disabled={busy}>
        <section className="editor-section plan-target">
          <details open={!ready || !stored}>
            <summary>论文目标 <small>{number(totals.words)} / {number(plan.target_words || null)} 字</small></summary>
            <PlanFields plan={plan} update={update} />
          </details>
          <div className="horizontal-actions">
            <button className="secondary" type="button" disabled={!plan.chapters.length || !Number.isSafeInteger(plan.target_words) || plan.target_words < plan.chapters.length || !mediaReady} onClick={() => setPlan(spreadBudget(plan))}>平均分配目标</button>
            <button className="secondary" type="button" disabled={!ready || !plan.chapters.length || plan.chapters.some((item) => !item.title.trim() || item.tasks.some((task) => !task.title.trim()))} onClick={() => void run("supplement", async () => {
                const supplemented = await request<Plan>("/api/plan/supplement", "POST", plan, undefined, documentHeader);
                setPlan(normalized(supplemented));
                setNotice({ message: "已补全各章的字数、图表、截止日和写作要点。", error: false });
            })}>{pending === "supplement" ? <Spinner /> : <Sparkles size={16} />}AI 补全</button>
            {(entry === "word" || stored) && upload}
          </div>
          <p className="hint">使用 AI 会发送主题、要求和目标。默认隐藏章节名、任务和原要点，可在隐私设置中调整。</p>
          {pending === "supplement" && <p className="hint" role="status">模型正在补全计划。</p>}
          {!documentHeader && <p className="hint">保存计划前，请先<button className="text-button" type="button" onClick={onConfigure}>选择跟踪的 Word 稿件</button>。</p>}
          {!mediaReady && <p className="hint">图表目标须为 0 到 {number(maxMediaTarget)} 之间的整数。</p>}
          {ready && !allocationReady && <p className="hint">各章字数、图片和表格的合计须与已填写的总目标一致，每章截止日须在总截止日当天或之前。</p>}
          {warnings.length > 0 && <ul className="outline-warnings">{warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
        </section>
        {chapter ? <section className="editor-section chapter-work" aria-label="当前章节设置">
          <div className="split"><h2>当前章节</h2><div className="row-tools">
            <button type="button" className="icon-button" aria-label="上移当前章节" disabled={selected === 0} onClick={() => moveChapter(-1)}><ArrowUp size={16} /></button>
            <button type="button" className="icon-button" aria-label="下移当前章节" disabled={selected === plan.chapters.length - 1} onClick={() => moveChapter(1)}><ArrowDown size={16} /></button>
            <button type="button" className="icon-button remove" aria-label="删除当前章节" onClick={deleteChapter}><Trash2 size={16} /></button>
          </div></div>
          <label>章节标题<input value={chapter.title} onChange={(event) => changeChapter({ title: event.target.value })} /></label>
          <div className="fields triple">
            <div className="brief-topic"><ListInput key={selected} label="Word 标题匹配词" entries={chapter.match_terms} onChange={(match_terms) => changeChapter({ match_terms })} /></div>
            <label>阶段字数<input type="number" min="1" step="1" value={chapter.target_words || ""} onChange={(event) => changeChapter({ target_words: Number(event.target.value) })} /></label>
            <label>阶段图片（张）<input type="number" min="0" max={maxMediaTarget} step="1" value={chapter.target_images} onChange={(event) => changeChapter({ target_images: Number(event.target.value) })} /></label>
            <label>阶段表格（个）<input type="number" min="0" max={maxMediaTarget} step="1" value={chapter.target_tables} onChange={(event) => changeChapter({ target_tables: Number(event.target.value) })} /></label>
            <label>阶段截止日<input type="date" value={chapter.deadline ?? ""} max={plan.deadline} onChange={(event) => changeChapter({ deadline: event.target.value || null })} /></label>
          </div>
          <div className="split"><h3>写作任务</h3><button type="button" className="text-button" onClick={() => changeChapter({ tasks: [...chapter.tasks, { title: "", level: 2, done: false }] })}><Plus size={15} />添加任务</button></div>
          {chapter.tasks.length > 0 && <ol className="editable-tasks">{chapter.tasks.map((task, index) => <li key={index} data-level={task.level}>
            <input type="checkbox" aria-label={`标记任务 ${index + 1} 完成`} checked={task.done} onChange={(event) => setPlan(updateTask(plan, selected, index, { done: event.target.checked }))} />
            <input aria-label={`任务 ${index + 1} 标题`} value={task.title} onChange={(event) => setPlan(updateTask(plan, selected, index, { title: event.target.value }))} />
            <select aria-label={`任务 ${index + 1} 层级`} value={task.level} onChange={(event) => setPlan(updateTask(plan, selected, index, { level: Number(event.target.value) }))}>
              {[2, 3, 4, 5, 6, 7, 8, 9].map((level) => <option key={level} value={level}>{level} 级</option>)}
            </select>
            <button type="button" className="icon-button remove" aria-label={`删除任务 ${index + 1}`} onClick={() => changeChapter({ tasks: chapter.tasks.filter((_, taskIndex) => taskIndex !== index) })}><Trash2 size={15} /></button>
          </li>)}</ol>}
          <ListInput key={`points-${selected}`} label="写作要点" entries={chapter.points} onChange={(points) => changeChapter({ points })} multiline />
          <button className="text-button" type="button" disabled={!ready || !chapter.title.trim() || !chapter.deadline || !chapter.target_words} onClick={() => void run("rewrite", async () => {
            const result = await request<{ points: string[] }>("/api/plan/rewrite", "POST", { plan: { ...plan, chapters: [chapter] }, chapter_index: 0 }, undefined, documentHeader);
            changeChapter({ points: result.points });
            setNotice({ message: "写作要点已更新。", error: false });
          })}>{pending === "rewrite" ? <Spinner /> : <Sparkles size={16} />}AI 生成本章要点</button>
        </section> : <p className="hint">在左侧添加章节。</p>}
      </fieldset> : chapter && <div className="reading-layout">
        <article className="panel chapter-sheet">
          <header className="reading-head">
            <span className="chapter-bookmark" aria-label={`第 ${selected + 1} 章`}>{String(selected + 1).padStart(2, "0")}</span>
            <div>
              <h2>{chapter.title}</h2>
              {chapter.deadline && <p><CalendarDays size={14} />本章截止 <time>{chapter.deadline}</time></p>}
            </div>
          </header>
          <ChapterCounts chapter={chapter} progress={progress} />
          <section className="next-task">
            {nextTask >= 0 ? <>
              <div><span>下一项写作任务</span><strong>{chapter.tasks[nextTask].title}</strong></div>
              <button className="primary" type="button" disabled={busy} onClick={() => toggleTask(nextTask)}><Check size={16} />标为完成</button>
            </> : chapter.tasks.length ? <strong><Check size={18} />本章任务已完成</strong>
              : <><strong>本章还没有任务</strong><button className="secondary" type="button" onClick={openEditor}>添加写作任务</button></>}
          </section>
          {chapter.tasks.length > 0 && <section className="reading-section">
            <div className="split"><h2>本章任务</h2><small>已完成 {chapter.tasks.filter(task => task.done).length} / {chapter.tasks.length}</small></div>
            <ol className="reading-tasks">
              {chapter.tasks.map((task, index) => <li key={index} data-level={task.level} className={task.done ? "completed" : ""}>
                <label className="check"><input type="checkbox" checked={task.done} disabled={busy} onChange={() => toggleTask(index)} />{task.title}</label>
              </li>)}
            </ol>
          </section>}
        </article>
        <aside className="writing-margin">
          <div className="panel today-goal">
            <GoalSummary production={dashboard?.production} />
            <p><CalendarDays size={15} />总截止日 <time>{dashboard?.goal.deadline ?? "待设置"}</time></p>
          </div>
          {guidance.length > 0 && <section className="writing-notes">
            <h2><Pin size={16} />写作要点</h2>
            <ul>{guidance.map((point, index) => <li key={index}>{point}</li>)}</ul>
          </section>}
        </aside>
      </div>}
    </section>
  </div>;
}
