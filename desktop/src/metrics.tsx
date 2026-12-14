import { dailyGoalSuffix, delta, number, percent, productionKinds } from "./api";
import type { ChapterProgress, ProductionProgress } from "./api";
import { FileText, Image, Table2 } from "./icons";

const icons = { words: FileText, images: Image, tables: Table2 };

export function GoalSummary({ production, overall = false }: { production?: ProductionProgress; overall?: boolean }) {
  const ratio = overall ? production?.overall : production?.today;
  const value = ratio == null ? null : Math.max(0, Math.min(1, ratio));
  return <section className={overall ? "goal-summary overall" : "goal-summary"}>
    <div className="goal-ring">
      <svg viewBox="0 0 100 100" aria-hidden="true" fill="none" strokeWidth="7">
        <circle cx="50" cy="50" r="45" />
        {value != null && value > 0 && <circle className="ring-value" cx="50" cy="50" r="45"
          pathLength="100" strokeDasharray={`${value * 100} 100`} strokeLinecap="round" transform="rotate(-90 50 50)" />}
      </svg>
      <h2>{overall ? "总体进度" : "今日进度"}</h2>
      <strong>{percent(value)}</strong>
    </div>
    <dl>{productionKinds.map(({ key, label, unit }) => {
      const Icon = icons[key];
      const metric = production?.metrics[key];
      const target = overall ? metric?.target : metric?.daily_goal;
      return <div key={key}>
        <dt><Icon size={15} />{label}</dt>
        <dd><b>{overall ? number(metric?.current) : delta(metric?.delta)}</b>{dailyGoalSuffix(target)} {unit}</dd>
      </div>;
    })}</dl>
  </section>;
}

export function ChapterCounts({ chapter, progress }: {
  chapter: Pick<ChapterProgress, "title" | "target_words" | "target_images" | "target_tables">;
  progress?: ChapterProgress;
}) {
  return <dl className="chapter-counts">{productionKinds.map(({ key, label, unit }) => {
    const Icon = icons[key];
    const target = chapter[`target_${key}`];
    const current = progress?.[`current_${key}`];
    return <div key={key}>
      <dt><Icon size={15} />{label}</dt>
      <dd><b>{number(current)}</b>{target > 0 && ` / ${number(target)}`} {unit}</dd>
      {target > 0 && current != null && <progress aria-label={`${chapter.title}${label}进度`} max={target} value={current} />}
    </div>;
  })}</dl>;
}
