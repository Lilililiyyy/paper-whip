import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";
import { ArrowUpRight, Camera, ChartNoAxesCombined, ClipboardList, FileText, FolderOpen, Settings2 } from "./icons";
import { activityLegend, activityDuration as duration, control, dailyGoalSuffix, delta, errorMessage, native, number, percent, productionKinds, request, useDashboard } from "./api";
import type { ActivityDay, ActivityHistory, Dashboard, ProductionDay } from "./api";
import { PlanEditor } from "./plan";
import { SettingsEditor } from "./settings";
import { Brand, Feedback, Manuscript, Spinner, Status } from "./shared";

type Tab = "plan" | "progress" | "settings";
const tabs = [
  { id: "plan", label: "写作台", icon: ClipboardList },
  { id: "progress", label: "进度与日报", icon: ChartNoAxesCombined },
  { id: "settings", label: "设置", icon: Settings2 },
] as const;

function tabFromHash(): Tab {
  const hash = location.hash.slice(1);
  return tabs.find((tab) => tab.id === hash)?.id ?? "plan";
}

export function Workspace() {
  const [tab, setTab] = useState<Tab>(tabFromHash);
  const { dashboard, foreground, offline, refresh } = useDashboard(true);

  useEffect(() => {
    const onHashChange = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  function navigate(next: Tab) {
    history.replaceState(null, "", `#${next}`);
    setTab(next);
    window.scrollTo(0, 0);
  }

  return <div className="workspace-shell">
    <header className="workbench-header">
      <Brand />
      <nav aria-label="工作区" className="workbench-nav">
        {tabs.map(({ id, label, icon: Icon }) => <button key={id} type="button" className={tab === id ? "nav-current" : ""} aria-current={tab === id ? "page" : undefined} onClick={() => navigate(id)}><Icon size={19} />{label}</button>)}
      </nav>
      <div className="workbench-file">
        <Manuscript dashboard={dashboard} onSelect={() => navigate("settings")} />
        <Status dashboard={dashboard} foreground={foreground} offline={offline} />
      </div>
    </header>
    <main className={tab === "plan" ? "workbench-main main-writing" : "workbench-main"}>
      {offline && <div className="workspace-offline"><Feedback text="本机服务暂时不可用，正在重连。" error /></div>}
      <div hidden={tab !== "plan"}>{dashboard ? <PlanEditor dashboard={dashboard} onSave={() => void refresh()} onConfigure={() => navigate("settings")} /> : <div className="loading-document"><Spinner /> 正在读取稿件和计划</div>}</div>
      <div hidden={tab !== "progress"}><h1 className="workbench-title">进度与日报</h1><ProgressView active={tab === "progress"} dashboard={dashboard} refresh={() => void refresh()} /></div>
      <div hidden={tab !== "settings"}><h1 className="workbench-title">设置</h1><SettingsEditor active={tab === "settings"} date={dashboard?.date}
        activityRevision={dashboard?.activity_revision} onSave={() => void refresh()}
        trackedFile={dashboard?.paper_file} lastSnapshot={dashboard?.last_snapshot} onShowProgress={() => navigate("progress")} /></div>
    </main>
  </div>;
}

function dateNavigation(event: KeyboardEvent<HTMLButtonElement>, index: number, weekSize = 1) {
  const offsets: Record<string, number | undefined> = { ArrowLeft: -weekSize, ArrowRight: weekSize, ArrowUp: -1, ArrowDown: 1 };
  const offset = offsets[event.key];
  if (offset === undefined) return;
  event.preventDefault();
  const group = event.currentTarget.closest("[data-chart-dates]");
  group?.querySelectorAll<HTMLButtonElement>("button")[index + offset]?.focus();
}

function writingLevel(day: ProductionDay) {
  if (productionKinds.some(({ key }) => day[key] > 0)) {
    return day.today != null && day.today > 0 ? String(Math.min(4, Math.ceil(day.today * 4))) : "changed";
  }
  if (productionKinds.some(({ key }) => day[key] < 0)) return "reduced";
  return day.snapshots ? "saved" : "none";
}

function writingDescription(day: ProductionDay) {
  if (!day.snapshots && writingLevel(day) === "none") return `${day.date}，当日没有快照`;
  const counts = productionKinds.map(({ key, label, unit }) => `${label} ${delta(day[key])} ${unit}`).join("，");
  return `${day.date}，${counts}${day.today == null ? "" : `，当日进度 ${percent(day.today)}`}`;
}

function WritingHeatmap({ days, selected, onSelect }: { days: ProductionDay[]; selected: string; onSelect: (date: string) => void }) {
  const current = days.find((day) => day.date === selected) ?? days.at(-1);
  if (!current) return <div className="empty">保存 Word 稿件后，写作变化将在这里显示。</div>;
  const start = (new Date(`${days[0].date}T00:00:00Z`).getUTCDay() + 6) % 7;
  const weeks: (ProductionDay | undefined)[][] = [];
  const cells: (ProductionDay | undefined)[] = [...Array<undefined>(start).fill(undefined), ...days];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  const months = weeks.map((week, index) => {
    const firstOfMonth = (day?: ProductionDay) => day?.date.slice(8) === "01";
    const label = week.find(firstOfMonth) ?? (index === 0 && !weeks[1]?.some(firstOfMonth) ? week.find(Boolean) : undefined);
    return label ? `${Number(label.date.slice(5, 7))}月` : "";
  });
  return <>
    <div className="writing-calendar" role="group" aria-label="最近 91 天写作热力图">
      <div className="calendar-weekdays" aria-hidden="true"><span>一</span><span>三</span><span>五</span><span>日</span></div>
      <div className="calendar-body">
        <div className="calendar-months" aria-hidden="true">{months.map((month, index) => <span key={index}>{month}</span>)}</div>
        <div className="calendar-cells" data-chart-dates>
          {cells.map((day, index) => day ? <button
            key={day.date} type="button" className="heat-cell" data-level={writingLevel(day)}
            aria-label={writingDescription(day)} title={writingDescription(day)} aria-pressed={current.date === day.date}
            tabIndex={current.date === day.date ? 0 : -1}
            onFocus={() => onSelect(day.date)} onClick={() => onSelect(day.date)} onKeyDown={(event) => dateNavigation(event, index - start, 7)}
          /> : <span key={index} aria-hidden="true" />)}
        </div>
      </div>
    </div>
    <div className="chart-legend heat-legend">
      <span><i data-level="none" />无快照</span>
      <span><i data-level="saved" />有快照</span>
      <span><i data-level="reduced" />净减少</span>
      <span><i data-level="changed" />有推进</span>
      <span className="heat-scale">目标进度{[1, 2, 3, 4].map((level) => <i key={level} data-level={level} aria-hidden="true" />)}100%</span>
    </div>
    <div className="chart-detail writing-detail" aria-live="polite">
      <div className="split"><strong>{current.date}</strong>
        <small>{writingLevel(current) === "none" ? "当日没有快照" : `当日进度 ${percent(current.today)}`}</small>
      </div>
      {writingLevel(current) !== "none" && <dl className="chart-detail-values">{productionKinds.map(({ key, label, unit }) =>
        <div key={key}><dt>{label}</dt><dd>{delta(current[key])} {unit}</dd></div>)}</dl>}
    </div>
  </>;
}

function activityTotal(day: ActivityDay) {
  return Object.values(day.seconds).reduce((sum, seconds) => sum + seconds, 0);
}

function supervisionLabel(day: ActivityDay) {
  return day.supervised_seconds > 0 ? `监督 ${duration(day.supervised_seconds)}` : "无监督记录";
}

function ActivityChart({ history, selected, onSelect }: { history: ActivityHistory; selected: string; onSelect: (date: string) => void }) {
  const days = history.days;
  const current = days.find((day) => day.date === selected) ?? days.at(-1);
  if (!current || !days.some((day) => day.supervised_seconds > 0)) return <div className="empty">最近 14 天还没有监督记录。</div>;
  if (!history.available) return <div className="empty">暂时无法读取监督期间的活动。</div>;
  const categories = activityLegend(history.activity_categories).filter(({ id }) => days.some((day) => day.seconds[id] > 0));
  const currentCategories = categories.filter(({ id }) => current.seconds[id] > 0);
  const maxSeconds = Math.max(1800, Math.ceil(Math.max(...days.map(activityTotal)) / 1800) * 1800);
  return <>
    <div className="activity-chart" role="group" aria-label="最近 14 天监督活动堆叠柱状图">
      <div className="activity-axis" aria-hidden="true"><span>{duration(maxSeconds).replace(" 0 分", "")}</span><span>{duration(maxSeconds / 2).replace(" 0 分", "")}</span><span>0</span></div>
      <div className="activity-bars" data-chart-dates>
        {days.map((day, index) => {
          let baseline = 100;
          const details = categories.filter(({ id }) => day.seconds[id] > 0)
            .map(({ id, name }) => `${name} ${duration(day.seconds[id])}`).join("，");
          const description = `${day.date}，${supervisionLabel(day)}${details ? `，${details}` : ""}`;
          return <button
            key={day.date} type="button" className="activity-day" aria-label={description} title={description}
            aria-pressed={current.date === day.date} tabIndex={current.date === day.date ? 0 : -1}
            onFocus={() => onSelect(day.date)} onClick={() => onSelect(day.date)} onKeyDown={(event) => dateNavigation(event, index)}
          >
            <svg viewBox="0 0 24 100" preserveAspectRatio="none" aria-hidden="true">
              {categories.map(({ id, color }) => {
                const height = ((day.seconds[id] ?? 0) / maxSeconds) * 100;
                baseline -= height;
                return height > 0 && <rect key={id} fill={color} x="2" y={baseline} width="20" height={height} />;
              })}
            </svg>
            <span className="activity-date" aria-hidden="true">{day.date.slice(5).replace("-", "/")}</span>
          </button>;
        })}
      </div>
    </div>
    {categories.length > 0 && <div className="chart-legend activity-legend" aria-label="活动类别">{categories.map(({ id, name, color }) =>
      <span key={id}><i style={{ backgroundColor: color }} />{name}</span>)}</div>}
    <div className="chart-detail" aria-live="polite">
      <div className="split"><strong>{current.date}</strong>
        <small>{supervisionLabel(current)}</small>
      </div>
      {currentCategories.length > 0 && <dl className="chart-detail-values">{currentCategories
        .map(({ id, name, color }) => <div key={id}><dt><i style={{ backgroundColor: color }} />{name}</dt><dd>{duration(current.seconds[id])}</dd></div>)}</dl>}
    </div>
  </>;
}

function ProgressView({ active, dashboard, refresh }: { active: boolean; dashboard: Dashboard | null; refresh: () => void }) {
  const [selected, setSelected] = useState("");
  const [html, setHtml] = useState("");
  const [reportError, setReportError] = useState("");
  const [pending, setPending] = useState("");
  const [notice, setNotice] = useState({ text: "", error: false });
  const [historyDate, setHistoryDate] = useState("");
  const [writing, setWriting] = useState<{ documentId: string | null; days: ProductionDay[] } | null>(null);
  const [activity, setActivity] = useState<ActivityHistory | null>(null);
  const [writingError, setWritingError] = useState(false);
  const [activityError, setActivityError] = useState(false);
  const reportDates = dashboard?.reports ?? [];
  const date = reportDates.includes(selected) ? selected : reportDates[0];
  const documentId = dashboard?.document_id ?? null;
  const dashboardDate = dashboard?.date;
  const writingDays = writing?.documentId === documentId ? writing.days : null;

  useEffect(() => {
    if (!active || !dashboardDate) return;
    const abort = new AbortController();
    setWritingError(false);
    request<{ days: ProductionDay[] }>("/api/progress/history?days=91", "GET", undefined, abort.signal).then(({ days }) => {
      if (!abort.signal.aborted) setWriting({ documentId, days });
    }).catch(() => { if (!abort.signal.aborted) setWritingError(true); });
    return () => abort.abort();
  }, [active, documentId, dashboardDate, dashboard?.last_snapshot, dashboard?.goal.target, dashboard?.goal.deadline,
    dashboard?.production?.metrics.images.target, dashboard?.production?.metrics.tables.target]);

  useEffect(() => {
    if (!active || !dashboardDate) return;
    const abort = new AbortController();
    async function load() {
      try {
        const result = await request<ActivityHistory>("/api/activity/history?days=14", "GET", undefined, abort.signal);
        if (abort.signal.aborted) return;
        setActivity(result);
        setActivityError(false);
      } catch {
        if (!abort.signal.aborted) setActivityError(true);
      }
    }
    void load();
    const timer = window.setInterval(() => void load(), 35000);
    return () => { abort.abort(); window.clearInterval(timer); };
  }, [active, dashboardDate, documentId, dashboard?.status?.activity_available, dashboard?.status?.supervision_revision, dashboard?.activity_revision, dashboard?.aw_timeline]);

  useEffect(() => {
    const abort = new AbortController();
    if (!date) return;
    setHtml("");
    setReportError("");
    fetch(`/api/reports/${encodeURIComponent(date)}`, { signal: abort.signal }).then(async (response) => {
      if (!response.ok) throw new Error("这份日报暂时无法读取。");
      setHtml(await response.text());
    }).catch((error: unknown) => {
      if (!abort.signal.aborted) setReportError(errorMessage(error));
    });
    return () => abort.abort();
  }, [date, dashboard?.document_id, dashboard?.reports_revision]);

  async function perform(action: "snapshot" | "summary") {
    setPending(action);
    setNotice({ text: "", error: false });
    try {
      await control(action);
      setNotice({ text: action === "snapshot" ? "已请求保存快照。" : "已请求生成日报。", error: false });
      refresh();
    } catch (error) { setNotice({ text: errorMessage(error), error: true }); }
    finally { setPending(""); }
  }

  async function openNative(command: string, args?: Record<string, unknown>) {
    try { await native?.invoke(command, args); }
    catch (error) { setNotice({ text: errorMessage(error), error: true }); }
  }

  async function openReports() {
    try { await request("/api/control/open-reports", "POST", {}); }
    catch (error) { setNotice({ text: errorMessage(error), error: true }); }
  }

  const chapters = dashboard?.chapters ?? [];
  const goal = dashboard?.goal;
  const production = dashboard?.production;
  const daysLeft = goal?.days_to_deadline;
  const summary = dashboard?.status?.summary_state;
  const summarizing = pending === "summary" || summary === "pending";
  let deadlineLabel = "—";
  if (daysLeft === 0) deadlineLabel = "今日截止";
  if (daysLeft != null && daysLeft > 0) deadlineLabel = `剩 ${number(daysLeft)} 日`;
  if (daysLeft != null && daysLeft < 0) deadlineLabel = `逾期 ${number(-daysLeft)} 日`;
  return <div className="progress-layout">
    <dl className="progress-totals">
      <div><dt>今日进度</dt><dd>{percent(production?.today)}</dd><ul>{productionKinds.map(({ key, label, unit }) => {
        const metric = production?.metrics[key];
        return <li key={key}><span>{label}</span><strong>{delta(metric?.delta)}{dailyGoalSuffix(metric?.daily_goal)} {unit}</strong></li>;
      })}</ul></div>
      <div><dt>总体进度</dt><dd>{percent(production?.overall)}</dd><ul>{productionKinds.map(({ key, label, unit }) => {
        const metric = production?.metrics[key];
        return <li key={key}><span>{label}</span><strong>{number(metric?.current)}{metric?.target != null && metric.target > 0 && ` / ${number(metric.target)}`} {unit}</strong></li>;
      })}</ul></div>
      <div><dt>总截止日</dt><dd>{deadlineLabel}</dd><p>{goal?.deadline ?? "待设置"}</p></div>
    </dl>
    <div className="form-actions panel"><div><h2>写作记录</h2><p>{dashboard?.last_snapshot ? `最近快照 ${dashboard.last_snapshot.slice(0, 16).replace("T", " ")}` : "等待第一次保存快照"}</p></div>
      <div className="horizontal-actions"><button className="secondary" type="button" disabled={Boolean(pending)} onClick={() => void perform("snapshot")}>
        {pending === "snapshot" ? <Spinner /> : <Camera size={17} />}立即快照</button>
        <button className="primary" type="button" disabled={Boolean(pending) || summarizing || !dashboard?.paper_file} onClick={() => void perform("summary")}>
          {summarizing ? <Spinner /> : <FileText size={17} />}{summarizing ? "总结中…" : summary === "error" ? "重试总结" : "总结今日"}</button></div>
    </div>
    <Feedback text={notice.text} error={notice.error} />
    <div className="progress-grid">
      <section className="panel writing-history"><div className="panel-head"><h2>写作热力图</h2><p>最近 91 天 · 文字、图片和表格的净变化</p></div>
        {writingDays ? <WritingHeatmap days={writingDays} selected={historyDate} onSelect={setHistoryDate} />
          : <div className="empty">{writingError ? "暂时无法读取写作记录。" : "正在读取写作记录…"}</div>}
      </section>
      <section className="panel activity-history"><div className="panel-head"><h2>每日监督活动</h2><p>最近 14 天 · 监督开启期间</p></div>
        {activity ? <ActivityChart history={activity} selected={historyDate} onSelect={setHistoryDate} />
          : <div className="empty">{activityError ? "暂时无法读取活动记录。" : "正在读取活动记录…"}</div>}
        {dashboard?.aw_timeline && (native ? <button className="text-button" type="button" onClick={() => void openNative("open_activity", { url: dashboard.aw_timeline })}>打开活动时间线<ArrowUpRight size={15} /></button> : <a className="text-button" href={dashboard.aw_timeline} target="_blank" rel="noreferrer">打开活动时间线<ArrowUpRight size={15} /></a>)}
      </section>
      <section className="panel chapter-progress"><div className="panel-head"><h2>章节进度</h2></div>
        {chapters.length ? chapters.map((chapter, index) => <div className="progress-row" key={index}>
          <div className="split"><strong>{chapter.title}</strong>{chapter.deadline && <small>截止 {chapter.deadline}</small>}</div>
          <dl className="chapter-counts">{productionKinds.map(({ key, label, unit }) => {
            const target = chapter[`target_${key}`];
            const current = chapter[`current_${key}`];
            return <div key={key}><dt>{label}</dt><dd>{number(current)}{target > 0 && ` / ${number(target)}`} {unit}</dd>
              {target > 0 && <progress aria-label={`${chapter.title}${label}进度`} max={target} value={current} />}
            </div>;
          })}</dl>
        </div>) : dashboard?.stats.sections.length ? dashboard.stats.sections.map((section, index) => <div className="progress-row" key={index}>
          <strong>{section.path || section.name}</strong>
          <dl className="chapter-counts"><div><dt>文字</dt><dd>{number(section.total)} 字</dd></div>
            <div><dt>图片</dt><dd>{number(section.images)} 张</dd></div><div><dt>表格</dt><dd>{number(section.tables)} 个</dd></div></dl>
        </div>) : <div className="empty">保存稿件并建立章节计划后查看进度。</div>}
      </section>
      <section className="panel reports-panel"><div className="panel-head split"><h2>写作日报</h2>
        <button className="text-button" type="button" onClick={() => void openReports()}><FolderOpen size={16} />打开目录</button>
      </div>
        {reportDates.length ? <><label className="report-date">日报日期<select value={date} onChange={(event) => setSelected(event.target.value)}>{reportDates.map((item) => <option key={item}>{item}</option>)}</select></label>
          {reportError ? <Feedback text={reportError} error /> : html ? <article className="report-body" dangerouslySetInnerHTML={{ __html: html }} /> : <div className="empty">正在读取日报…</div>}
        </> : <div className="empty">暂无归档。点击「总结今日」查看当天的记录。</div>}
      </section>
    </div>
  </div>;
}
