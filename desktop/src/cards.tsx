import { useEffect, useRef, useState } from "react";
import { delta, errorMessage, number, percent } from "./api";
import type { Dashboard, ProductionDay } from "./api";
import { progressStats, saveBlob } from "./writing";
import { ChartNoAxesCombined } from "./icons";
import "./cards.css";

type Design = "today" | "history" | "badge";
const designs = { today: "今日收工卡", history: "91 天热力图", badge: "里程碑达成卡" };
type PublicCard = {
  date: string; words: number; images: number; tables: number; today: number | null; overall: number | null;
  left: number | null; focus: number | null; days: ProductionDay[]; quote: string;
};

// The painter receives numbers, dates and a built-in phrase. No manuscript or activity strings.
function publicCard(dashboard: Dashboard, days: ProductionDay[], quote: string): PublicCard {
  const { today, overall, metrics } = dashboard.production;
  let observed = 0, focused = 0;
  for (const group of dashboard.activity_categories ?? []) {
    if (group.id === "afk" || group.id === "unknown") continue;
    const seconds = dashboard.focus[group.id] ?? 0;
    observed += seconds;
    if (group.role === "work" || group.role === "writing") focused += seconds;
  }
  return { date: dashboard.date, today, overall, days, quote, left: dashboard.goal.days_to_deadline,
    words: metrics.words.delta, images: metrics.images.delta, tables: metrics.tables.delta,
    focus: observed ? focused / observed : null };
}

function paint(canvas: HTMLCanvasElement, data: PublicCard, kind: Design, alias: string) {
  const ctx = canvas.getContext("2d")!;
  const stats = progressStats(data.days, data.overall);
  const ink = "#172f2a", green = "#145746", blue = "#3877b9", mint = "#b8ebc9", slate = "#5d706b";
  const sans = '"Segoe UI", "Microsoft YaHei UI", sans-serif';
  const serif = '"STZhongsong", "Noto Serif SC", SimSun, serif';
  const text = (value: string, x: number, y: number, size: number, color = ink, weight = 500, face = sans, width = 880) => {
    ctx.fillStyle = color;
    ctx.font = `${weight} ${size}px ${face}`;
    ctx.fillText(value, x, y, width);
  };
  const rect = (x: number, y: number, w: number, h: number, color: string, r = 0) => {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, r);
    ctx.fill();
  };
  const ring = (x: number, value: number | null, label: string, color: string) => {
    ctx.lineWidth = 14;
    ctx.lineCap = "round";
    for (const [ratio, stroke] of [[1, "#e4eee9"], [value ?? 0, color]] as const) {
      if (!ratio) continue;
      ctx.beginPath();
      ctx.arc(x, 900, 85, -Math.PI / 2, (2 * ratio - .5) * Math.PI);
      ctx.strokeStyle = stroke;
      ctx.stroke();
    }
    ctx.textAlign = "center";
    text(percent(value), x, 901, 39, ink, 700);
    text(label, x, 945, 24, slate);
    ctx.textAlign = "left";
  };
  ctx.textAlign = "left";
  rect(0, 0, 1080, 1440, "#f2f6f4");
  rect(36, 36, 1008, 1368, "white", 26);
  rect(36, 36, 1008, 696, green, 26);
  rect(36, 700, 1008, 44, green);
  ctx.fillStyle = "#edbb68";
  ctx.beginPath();
  ctx.moveTo(877, 36); ctx.lineTo(970, 36); ctx.lineTo(970, 186); ctx.lineTo(923, 154); ctx.lineTo(877, 186);
  ctx.fill();
  text(data.date.replaceAll("-", "  /  "), 102, 135, 34, mint, 600);
  text(alias || designs[kind], 102, 237, 54, "#fff", 700, serif, 740);

  if (kind === "history") {
    text(`${stats.active} 天有推进   ·   累计净增 ${delta(stats.net)} 字`, 102, 324, 39, mint, 600);
    const peak = Math.max(1, stats.best);
    data.days.forEach((day, i) => {
      const level = day.words > 0 ? Math.ceil(4 * day.words / peak) : day.images > 0 || day.tables > 0 ? 1 : 0;
      rect(102 + Math.floor(i / 7) * 68, 383 + i % 7 * 45, 55, 34,
        ["#316f60", "#5fa985", "#89cea1", "#baefc3", "#e8ffc6"][level], 6);
    });
  } else if (kind === "badge") {
    text(stats.badges.at(-1) ?? "首次保存", 102, 441, 97, "#fff", 750, sans, 847);
    text(`连续写作 ${stats.streak} 天   ·   最多一天净增 ${number(stats.best)} 字`, 102, 550, 34, mint);
    text(`今日净增  ${delta(data.words)} 字`, 102, 668, 42, "#fff", 600);
  } else {
    text(delta(data.words), 93, 466, 179, "#fff", 700, sans, 835);
    text(`今日净增字数    /    图片 ${delta(data.images)}    表格 ${delta(data.tables)}`, 104, 549, 34, mint);
    const last = data.days.slice(-14);
    const peak = Math.max(1, ...last.map(day => Math.abs(day.words)));
    last.forEach((day, i) => {
      const height = Math.max(4, 88 * Math.abs(day.words) / peak);
      rect(104 + i * 63, 700 - height, 45, height, day.words < 0 ? "#e9a692" : i === 13 ? "#edbb68" : "#72b69a", 5);
    });
  }
  ring(201, data.today, "今日进度", "#168464");
  ring(443, data.overall, "总体进度", blue);
  const countdown = data.left == null ? "未设置" : data.left === 0 ? "今天" : data.left > 0 ? `剩 ${data.left} 天` : `已过 ${-data.left} 天`;
  [kind === "history" ? ["今日净增", delta(data.words) + " 字"] : ["连续写作", stats.streak + " 天"],
    ["专注占比", percent(data.focus)], ["截止日期", countdown]].forEach(([label, value], i) => {
    text(label, 618, 847 + i * 68, 29, slate);
    ctx.textAlign = "right";
    text(value, 975, 847 + i * 68, 35, ink, 650, sans, 213);
    ctx.textAlign = "left";
  });
  rect(102, 1053, 873, 2, "#dbe5e0");
  text("“", 93, 1185, 126, "#74ad92", 700, "Georgia");
  text(data.quote, 159, 1176, 40, green, 700, serif, 815);
  text("Made with 论文小皮鞭 (Paper Whip)", 104, 1344, 28, slate);
  ctx.textAlign = "right";
  text("·  " + data.date.slice(0, 4) + "  ·", 974, 1344, 28, slate);
}

function weekly(days: ProductionDay[]) {
  const recent = days.slice(-7);
  const sum = (key: "words" | "tables" | "images") => delta(recent.reduce((n, day) => n + day[key], 0));
  const stats = progressStats(recent);
  return [`组会写作周报 · ${recent[0].date} 至 ${recent.at(-1)!.date}`,
    `本周有 ${stats.active} 天推进，文字净增 ${sum("words")} 字，图片 ${sum("images")} 张，表格 ${sum("tables")} 个。`,
    `单日最高净增 ${number(stats.best)} 字。`, ...recent.map(d => `${d.date}    ${delta(d.words)} 字    图 ${delta(d.images)}    表 ${delta(d.tables)}`)].join("\n");
}

export function WritingCards({ dashboard, days, quote, privacy, openBadge }: {
  dashboard: Dashboard; days: ProductionDay[]; quote: string; privacy: boolean; openBadge: number;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [kind, setKind] = useState<Design>("today");
  const [alias, setAlias] = useState("");
  const [custom, setCustom] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const stats = progressStats(days, dashboard.production.overall);
  const badge = stats.badges.at(-1);
  const hasSnapshot = !!dashboard.last_snapshot;
  const [week, setWeek] = useState(false);
  const summary = weekly(days);
  function open(template: Design) {
    setMessage("");
    setCustom(false);
    setAlias("");
    setKind(template);
    dialog.current?.showModal();
  }
  useEffect(() => {
    if (openBadge && Date.now() - openBadge < 10000 && hasSnapshot) open("badge");
  }, [openBadge, hasSnapshot]);

  useEffect(() => {
    if (canvas.current) paint(canvas.current, publicCard(dashboard, days, quote), kind, !privacy && custom ? alias : "");
  }, [dashboard, days, quote, kind, alias, privacy, custom]);

  async function exportImage(copy: boolean) {
    setBusy(true);
    setMessage("");
    try {
      const blob = await new Promise<Blob>((resolve, reject) => canvas.current!.toBlob(value => value ? resolve(value) : reject(Error("无法生成 PNG。")), "image/png"));
      if (copy) {
        await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
        setMessage("图片已复制到剪贴板。");
      } else if (await saveBlob(`论文小皮鞭-${dashboard.date}-${kind}.png`, blob)) setMessage("战报已保存。");
    } catch (error) { setMessage(copy ? "剪贴板不可用，请保存 PNG。" : errorMessage(error)); }
    finally { setBusy(false); }
  }
  return <section className="panel writing-cards">
    <div className="record-line">
      <span>连续写作 <b>{stats.streak}</b> 天</span>
      <span>近 91 天净增 <b>{delta(stats.net)}</b> 字</span>
      <span>单日最高 <b>{number(stats.best)}</b> 字</span>
      {badge && <button type="button" className="badge-button" title={stats.badges.join(" · ")} onClick={() => open("badge")}>{badge}</button>}
      <div className="horizontal-actions">
        <button type="button" className="text-button" onClick={() => { setWeek(v => !v); setMessage(""); }}>组会周报</button>
        <button type="button" disabled={!hasSnapshot} className="primary" onClick={() => open("today")}><ChartNoAxesCombined size={16} />生成战报</button>
      </div>
    </div>
    {week && <div className="week-report">
      <pre>{summary}</pre>
      <button className="secondary" type="button" onClick={async () => {
        try { await navigator.clipboard.writeText(summary); setMessage("周报已复制。"); }
        catch { setMessage("剪贴板不可用，请选择上方文字复制。"); }
      }}>复制周报</button> <span role="status">{message}</span>
    </div>}
    <dialog className="card-dialog" ref={dialog} aria-labelledby="card-title" onClose={() => setMessage("")}>
      <div className="card-content">
        <canvas width="1080" height="1440" aria-label="脱敏战报预览" ref={canvas} />
        <div className="card-options">
          <div className="split"><h2 id="card-title">生成战报</h2>
            <button className="text-button" type="button" onClick={() => dialog.current?.close()}>关闭</button></div>
          <p className="muted">图片只在本机生成。默认不含稿件名、章节、路径、窗口标题或自定义语录。</p>
          {(Object.keys(designs) as Design[]).map(key => <button key={key} type="button" aria-pressed={kind === key}
            className="card-kind" onClick={() => { setKind(key); setMessage(""); }}>{designs[key]}</button>)}
          {!privacy && <label className="check"><input type="checkbox" checked={custom} onChange={e => setCustom(e.target.checked)} />显示自定义代号</label>}
          {!privacy && custom && <input aria-label="自定义代号" value={alias} placeholder="我的硕士论文" maxLength={18} onChange={e => setAlias(e.target.value)} />}
          <div className="horizontal-actions">
            <button className="primary" type="button" disabled={busy} onClick={() => void exportImage(false)}>保存 PNG</button>
            <button className="secondary" type="button" disabled={busy} onClick={() => void exportImage(true)}>复制图片</button>
          </div>
          {message && <p role="status">{message}</p>}
        </div>
      </div>
    </dialog>
  </section>;
}
