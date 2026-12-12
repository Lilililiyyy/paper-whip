import { ArrowUpRight, Check, CircleAlert, FileText, LoaderCircle } from "./icons";
import type { ActivityCategory, Category, Dashboard } from "./api";
import { activityLegend, activityDuration, captureStatus, fileName } from "./api";

export function Brand() {
  return <div className="brand"><img className="brand-mark" src={`${import.meta.env.BASE_URL}paper-whip.svg`} alt="" /><span>Paper Whip <small>论文小皮鞭</small></span></div>;
}

export function Status({ dashboard, foreground, offline }: { dashboard: Dashboard | null; foreground: Category | null; offline: boolean }) {
  const activity = captureStatus(dashboard, offline, foreground);
  const enabled = offline ? undefined : dashboard?.status?.supervision_enabled;
  const label = enabled ? `监督开启 · ${activity.label}` : activity.label;
  return <span className="status" data-enabled={enabled} title={label} aria-label={label}>
    <span className="status-dot" /><span className="status-label">{activity.label}</span>
  </span>;
}

export function Feedback({ text, error = false }: { text: string; error?: boolean }) {
  if (!text) return null;
  return <p className={`feedback${error ? " failure" : ""}`} role={error ? "alert" : "status"}>
    {error ? <CircleAlert size={16} /> : <Check size={16} />}{text}
  </p>;
}

export function Spinner() { return <LoaderCircle className="spinner" size={16} aria-hidden="true" />; }

export function Manuscript({ dashboard, onSelect }: { dashboard: Dashboard | null; onSelect: () => void }) {
  const selected = dashboard?.paper_file;
  return <button className="manuscript" type="button" onClick={onSelect} title={selected ?? "选择 Word 文档"}>
    <FileText size={20} /><span><small>跟踪稿件</small><strong>{fileName(selected) || "选择 Word 文档"}</strong></span><ArrowUpRight size={15} />
  </button>;
}

export function Focus({ focus, categories }: { focus?: Record<Category, number>; categories?: ActivityCategory[] }) {
  const items = activityLegend(categories).flatMap(({ id, name, color }) => {
    const seconds = focus?.[id] ?? 0;
    return seconds > 0 ? [{ id, name, color, seconds }] : [];
  });
  const total = items.reduce((sum, { seconds }) => sum + seconds, 0);
  if (!total) return <p className="muted">今天还没有监督活动记录。</p>;
  let offset = 0;
  return <div className="focus">
    <svg viewBox="0 0 400 8" preserveAspectRatio="none" role="img" aria-label="今天监督时段内各类活动的时长占比">
      {items.map(({ id, name, color, seconds }) => {
        const width = 400 * seconds / total;
        const x = offset;
        offset += width;
        return <rect key={id} x={x} width={width} y="0" height="8" fill={color}><title>{name} {activityDuration(seconds)}</title></rect>;
      })}
    </svg>
    <div className="focus-legend">{items.map(({ id, name, color, seconds }) => <span key={id}><i style={{ backgroundColor: color }} />{name} {activityDuration(seconds)}</span>)}</div>
  </div>;
}
