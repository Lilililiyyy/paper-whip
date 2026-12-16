import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { MouseEvent, PointerEvent } from "react";
import { captureStatus, control, delta, errorMessage, native, nativeEvents, number, percent, setSupervision, useDashboard } from "./api";
import type { ProductionMetric } from "./api";
import { ArrowUpRight, FileText, Image, Play, Square, Table2 } from "./icons";
import { useCoach } from "./coach";
import { Focus } from "./shared";
import "./island-move.css";

const SLOT_LIMIT = 12;
type IslandSide = "left" | "right" | null;

function ProgressRing({ label, value, overall = false }: {
  label: string;
  value: number | null | undefined;
  overall?: boolean;
}) {
  const ratio = value == null ? null : Math.min(1, Math.max(0, value));
  return <span className={`whip-island-ring${overall ? " overall" : ""}`} data-empty={!ratio}
    title={`${label} ${percent(ratio)}（文字、图片和表格）`} aria-hidden="true">
    <span>{percent(ratio)}</span>
    <svg viewBox="0 0 24 24" fill="none">
      <circle className="whip-ring-track" cx="12" cy="12" r="9.5" />
      <circle className="whip-ring-value" cx="12" cy="12" r="9.5" pathLength="100"
        strokeDasharray={`${(ratio ?? 0) * 100} 100`} transform="rotate(-90 12 12)" />
    </svg>
  </span>;
}

function MediaProgress({ label, unit, icon: Icon, metric }: {
  label: string;
  unit: string;
  icon: typeof Image;
  metric?: ProductionMetric;
}) {
  const target = metric?.target ?? 0;
  if (!metric || target <= 0) {
    return <div className="whip-island-metric">
      <div className="whip-metric-line">
        <span className="whip-metric-label"><Icon size={14} />{label}</span>
        <span className="whip-metric-count">
          {metric?.delta ? <strong data-added={metric.delta > 0} title={`今日净新增 ${delta(metric.delta)} ${unit}`}>{delta(metric.delta)}</strong> : null}
          {metric ? `累计 ${number(metric.current)} ${unit}` : "—"}
        </span>
      </div>
    </div>;
  }

  const completed = Math.min(metric.current, target);
  const progressLabel = `${label} ${number(metric.current)} / ${number(target)} ${unit}，今日净变化 ${delta(metric.delta)} ${unit}`;
  return <div className="whip-island-metric">
    <div className="whip-metric-line" aria-hidden="true">
      <span className="whip-metric-label">{target > SLOT_LIMIT && <Icon size={14} />}{label}</span>
      <span className="whip-metric-count">
        {metric.delta !== 0 && <strong data-added={metric.delta > 0}>{delta(metric.delta)}</strong>}
        {number(metric.current)} / {number(target)} {unit}
      </span>
    </div>
    {target <= SLOT_LIMIT
      ? <div className="whip-metric-slots" role="img" aria-label={progressLabel} title={progressLabel}>
        {Array.from({ length: target }, (_, index) => {
          const state = index >= completed ? "pending" : index < metric.previous ? "complete" : "added";
          return <span key={index} data-state={state} aria-hidden="true"><Icon size={14} strokeWidth={1.65} /></span>;
        })}
      </div>
      : <progress className="whip-metric-segments" max={target} value={completed} aria-label={progressLabel} />}
  </div>;
}

export function Island() {
  const { dashboard, foreground, offline, refresh } = useDashboard(true);
  const [expanded, setExpanded] = useState(false);
  const [side, setSide] = useState<IslandSide>(null);
  const [notice, setNotice] = useState("");
  const [inflight, setInflight] = useState<"supervision" | "summary" | null>(null);
  const shell = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const activityText = useRef<HTMLSpanElement>(null);
  const press = useRef<{ id: number; x: number; y: number } | null>(null);
  const didDrag = useRef(false);
  const production = dashboard?.production;
  const words = production?.metrics.words;
  const status = dashboard?.status;
  const enabled = offline ? undefined : status?.supervision_enabled;
  const remaining = dashboard?.goal.days_to_deadline;
  const report = status?.summary_state;
  const summarizing = inflight === "summary" || report === "pending";
  const summaryLabel = summarizing ? "总结中…" : report === "error" ? "重试总结" : "总结今日";
  const summaryTitle = summarizing ? "正在生成今日日报" : report === "ready" ? "今日日报已生成，点击更新" : summaryLabel;
  const coach = useCoach(dashboard, refresh);
  const activityLabel = coach.privacy ? (enabled ? "监督中" : "我的论文") : captureStatus(dashboard, offline, foreground).label;

  useLayoutEffect(() => {
    const element = activityText.current;
    if (!element) return;
    const measure = () => element.toggleAttribute("data-overflow", element.scrollWidth > element.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [activityLabel]);

  useEffect(() => {
    const bridge = native;
    if (!bridge) return;
    let active = true;
    let receivedChange = false;
    let unlisten: (() => void) | undefined;

    const followSide = async () => {
      if (nativeEvents) {
        unlisten = await nativeEvents.listen<IslandSide>("island-side", ({ payload }) => {
          receivedChange = true;
          if (active) setSide(payload);
        });
      }
      if (!active) {
        unlisten?.();
        return;
      }
      const initial = await bridge.invoke<IslandSide>("island_side");
      if (active && !receivedChange) setSide(initial ?? null);
    };

    void followSide().catch((error: unknown) => { if (active) setNotice(errorMessage(error)); });
    return () => {
      active = false;
      unlisten?.();
    };
  }, []);

  useEffect(() => {
    const element = shell.current;
    const bridge = native;
    if (!bridge || !element) return;
    let frame = 0;
    let previousHeight = 0;
    const width = Number.parseFloat(getComputedStyle(element).getPropertyValue("--island-width"));
    const resize = () => {
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => {
        const height = Math.ceil(element.getBoundingClientRect().height);
        if (height === previousHeight) return;
        previousHeight = height;
        void bridge.invoke("resize_island", { width, height }).catch((error: unknown) => setNotice(errorMessage(error)));
      });
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();
    return () => {
      observer.disconnect();
      window.cancelAnimationFrame(frame);
    };
  }, [side, expanded, !!coach.bubbleView]);

  function startPress(event: PointerEvent<HTMLButtonElement>) {
    if (event.button !== 0) return;
    didDrag.current = false;
    if (!native || event.pointerType !== "mouse") return;
    press.current = { id: event.pointerId, x: event.screenX, y: event.screenY };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function movePress(event: PointerEvent<HTMLButtonElement>) {
    const origin = press.current;
    if (!native || origin?.id !== event.pointerId || !(event.buttons & 1)) return;
    if (Math.hypot(event.screenX - origin.x, event.screenY - origin.y) < 5) return;
    didDrag.current = true;
    press.current = null;
    // The native drag must be able to take pointer capture while the primary button is held.
    event.currentTarget.releasePointerCapture(event.pointerId);
    void native.invoke("drag_island").catch((error: unknown) => setNotice(errorMessage(error)));
  }

  function toggleDetails(event: MouseEvent<HTMLButtonElement>) {
    if (event.detail !== 0 && didDrag.current) return;
    setExpanded((previous) => !previous);
  }

  async function perform(action: "supervision" | "summary") {
    setInflight(action);
    setNotice("");
    try {
      if (action === "supervision") await setSupervision(!enabled);
      else await control("summary");
      await refresh();
    } catch (error) {
      setNotice(errorMessage(error));
    } finally {
      setInflight(null);
    }
  }

  async function openWorkspace() {
    setNotice("");
    try {
      if (native) await native.invoke("show_workspace");
      else location.assign("/workspace");
    } catch (error) {
      setNotice(errorMessage(error));
    }
  }

  const statusLabel = enabled ? `监督开启，${activityLabel}` : activityLabel;
  const deadlineLabel = remaining == null ? "尚未设置截止日期" : remaining < 0 ? `已逾期 ${Math.abs(remaining)} 日` : `距离截止日期还有 ${remaining} 日`;
  const toggleLabel = `${expanded ? "收起" : "展开"}写作看板，${statusLabel}，今日进度 ${percent(production?.today)}，总体进度 ${percent(production?.overall)}，${deadlineLabel}`;

  return <main className="whip-island" ref={shell} data-side={side ?? undefined} data-expanded={expanded || !!coach.bubbleView} data-alert={coach.warning} data-writing={enabled && (foreground ?? status?.category) === "writing"} onKeyDown={(event) => {
    if (event.key === "Escape" && expanded) {
      setExpanded(false);
      toggle.current?.focus();
    }
  }}>
    <div className="whip-island-panel">
      <button className="whip-island-toggle" type="button" ref={toggle} data-movable={Boolean(native)}
        aria-expanded={expanded} aria-controls="island-detail" aria-label={toggleLabel}
        onPointerDown={startPress} onPointerMove={movePress}
        onPointerUp={() => { press.current = null; }}
        onLostPointerCapture={() => { press.current = null; }}
        onClick={toggleDetails}>
        <span className="whip-island-capture" aria-hidden="true">
          <span className="whip-island-dot" data-enabled={enabled} data-online={!offline} />
          <span ref={activityText} className="whip-island-live-activity" title={activityLabel}>{activityLabel}</span>
        </span>
        <span className="whip-island-rings">
          <ProgressRing label={coach.label ? "冲刺进度" : "今日进度"} value={coach.progress ?? production?.today} />
          <ProgressRing label="总体进度" value={production?.overall} overall />
        </span>
        <span className="whip-island-deadline" title={deadlineLabel} aria-hidden="true">
          {coach.label ? coach.label : remaining == null ? "—" : remaining < 0 ? `逾${Math.abs(remaining)}日` : `剩${remaining}日`}
        </span>
      </button>

      <div id="island-detail" className="whip-island-detail" hidden={!expanded && !coach.bubbleView}>
        {coach.bubbleView}
        {expanded && <>
        <section className="whip-island-writing" aria-label="今日文字与图表进度">
          <div className="whip-island-words">
            <div className="whip-island-words-line">
              <h2>今日文字</h2>
              <span><strong>{words ? `${delta(words.delta)} 字` : "—"}</strong>
                {words?.daily_goal != null && <small> / {number(words.daily_goal)} 字</small>}</span>
            </div>
            {words?.today != null && <progress aria-label="今日文字进度" max={1} value={Math.min(1, Math.max(0, words.today))} />}
          </div>
          <MediaProgress label="图片" unit="张" icon={Image} metric={production?.metrics.images} />
          <MediaProgress label="表格" unit="个" icon={Table2} metric={production?.metrics.tables} />
        </section>

        {!coach.privacy && <section className="whip-island-activity" aria-labelledby="island-activity-title">
          <h2 id="island-activity-title">今日监督活动</h2>
          <Focus focus={dashboard?.focus} categories={dashboard?.activity_categories} />
        </section>}
        {coach.tools}
        <div className="whip-island-actions">
          <button type="button" disabled={enabled === undefined || (!enabled && !dashboard?.paper_file) || Boolean(inflight)}
            title={!enabled && !dashboard?.paper_file ? "请先在写作台选择稿件" : enabled ? "停止监督" : "开启监督"}
            onClick={() => void perform("supervision")}>
            {enabled ? <Square size={14} /> : <Play size={14} />}{enabled ? "停止" : "开启"}
          </button>
          <button type="button" title={summaryTitle} disabled={!status || offline || !dashboard?.paper_file || Boolean(inflight) || summarizing} onClick={() => void perform("summary")}>
            <FileText size={13} />{summaryLabel}
          </button>
          <button type="button" title="打开写作台" onClick={() => void openWorkspace()}><ArrowUpRight size={13} />写作台</button>
        </div>
        {notice && <p className="whip-island-notice" role="alert">{coach.privacy ? "操作未完成" : notice}</p>}
        </>}
      </div>
    </div>
  </main>;
}
