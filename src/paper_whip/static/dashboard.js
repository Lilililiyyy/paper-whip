"use strict";

const byId = (id) => document.getElementById(id);
const numbers = new Intl.NumberFormat("zh-CN");
const dates = new Intl.DateTimeFormat("zh-CN", {
  month: "long", day: "numeric", weekday: "long",
});
const format = (value) => value == null ? "—" : numbers.format(value);
const signed = (value) => value > 0 ? "+" + format(value) : format(value);
const words = (value) => format(value) + " 字";
function cutoff(value) {
  if (value < 0) return "已逾期 " + format(Math.abs(value)) + " 天";
  return value === 0 ? "今天" : format(value) + " 天";
}
const daySelect = byId("report-date");
const modeSelect = byId("chart-mode");
const refresh = byId("refresh");
const palette = getComputedStyle(document.documentElement);
const color = (key) => palette.getPropertyValue(key).trim();
let chart;
let trend = [];
let reportRequest = 0;
let reportDate = "";

function text(id, value) {
  byId(id).textContent = value;
}

function element(tag, content = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = content;
  node.className = className;
  return node;
}

function renderOverview(data) {
  const {goal, stats, status} = data;
  const date = byId("today");
  date.dateTime = data.date;
  date.textContent = dates.format(new Date(data.date + "T00:00:00"));
  text("daily-delta", data.last_snapshot ? signed(goal.delta) : "—");
  if (!data.last_snapshot) {
    text("daily-note", "保存一次受监控的 Word 稿件，建立初始字数。");
  } else if (goal.days_to_deadline != null && goal.days_to_deadline < 0) {
    text("daily-note", "截止日 " + goal.deadline + " 已过。");
  } else if (goal.shortfall == null) {
    text("daily-note", "在配置中设置目标字数与截止日，即可查看每日目标。");
  } else {
    text("daily-note", goal.shortfall > 0 ? "距今日目标还差 " + words(goal.shortfall) : "已达到今日目标。");
  }
  const completion = byId("completion");
  completion.hidden = goal.completion == null;
  completion.value = goal.completion ?? 0;
  text("completion-percent", goal.completion == null ? "—" : Math.round(goal.completion * 100) + "%");
  text("total-words", goal.target == null ? "累计 " + words(goal.current) :
    format(goal.current) + " / " + words(goal.target));
  text("daily-goal", goal.daily_goal == null ? "—" : words(goal.daily_goal));
  text("deadline-days", goal.days_to_deadline == null ? "未设置" : cutoff(goal.days_to_deadline));
  byId("deadline-days").title = goal.deadline ?? "";
  ["chinese", "english", "images", "tables", "equations"].forEach((key) => text(key, format(stats[key])));
  text("assets", format(data.assets_added));
  if (data.last_snapshot) {
    byId("last-snapshot").dateTime = data.last_snapshot;
    text("last-snapshot", data.last_snapshot.slice(0, 16).replace("T", " "));
  }
  if (!status) {
    text("runtime-status", "看板独立运行");
  } else if (!status.supervision_enabled) {
    text("runtime-status", "监督未开启");
  } else if (status.activity_available === false) {
    text("runtime-status", "ActivityWatch 未连接");
  } else if (status.activity_available === true) {
    text("runtime-status", status.browser_available ? "活动监控运行中" : "活动监控运行中 · 无网页记录");
  } else {
    text("runtime-status", "正在连接 ActivityWatch");
  }
  const timeline = byId("aw-link");
  const url = new URL(data.aw_timeline);
  if (url.protocol === "http:" || url.protocol === "https:") {
    timeline.href = url.href;
    timeline.hidden = false;
  }
}

function renderChart() {
  const mode = modeSelect.value;
  const values = trend.map((entry) => entry[mode]);
  const ready = values.some((value) => value != null) && Boolean(window.Chart);
  const canvas = byId("word-chart");
  byId("chart-area").hidden = !ready;
  byId("trend-empty").hidden = ready;
  if (chart) {
    chart.destroy();
    chart = null;
  }
  if (!ready) {
    text("trend-empty", values.some((value) => value != null) ? "图表未能加载，可以查阅下方数据。" :
      mode === "days_to_deadline" ? "设置截止日后即可查看倒计时。" : "保存一次论文后，这里会显示你的写作轨迹。");
    return;
  }
  const label = modeSelect.selectedOptions[0].textContent;
  canvas.setAttribute("aria-label", "最近十四天" + label + "趋势图");
  chart = new window.Chart(canvas, {
    type: mode === "delta" ? "bar" : "line",
    data: {
      labels: trend.map((entry) => entry.date.slice(5)),
      datasets: [{
        label,
        data: values,
        backgroundColor: values.map((value) => value < 0 ? color("--alert") : color("--mark")),
        borderColor: color("--mark"),
        borderRadius: 3,
        borderSkipped: false,
        maxBarThickness: 26,
        borderWidth: mode === "delta" ? 0 : 2,
        pointRadius: 2.6,
      }],
    },
    options: {
      animation: false,
      maintainAspectRatio: false,
      interaction: {mode: "index", intersect: false},
      plugins: {legend: {display: false}},
      scales: {
        x: {grid: {display: false}, ticks: {maxRotation: 0, maxTicksLimit: 7, color: color("--muted")}},
        y: {
          beginAtZero: mode !== "days_to_deadline",
          grid: {color: color("--line")},
          ticks: {maxTicksLimit: 6, precision: 0, color: color("--muted")},
        },
      },
    },
  });
}

function renderTrend(rows) {
  trend = rows;
  modeSelect.querySelector('[value="days_to_deadline"]').disabled =
    !rows.some((entry) => entry.days_to_deadline != null);
  const trendRows = byId("trend-rows");
  trendRows.replaceChildren();
  byId("trend-details").hidden = !rows.some((entry) => entry.delta != null || entry.days_to_deadline != null);
  for (const entry of rows) {
    const row = element("tr");
    const label = element("th", entry.date);
    label.scope = "row";
    row.append(label);
    for (const value of [signed(entry.delta), format(entry.current), format(entry.daily_goal), format(entry.days_to_deadline)]) {
      row.append(element("td", value));
    }
    trendRows.append(row);
  }
  renderChart();
}

function renderSections(stats) {
  const destination = byId("section-list");
  const hasTargets = stats.sections.some((section) => section.target != null);
  text("section-caption", hasTargets ? "已设目标的章节显示完成度，其余显示全文字数占比" :
    "按文档排列 · 进度条表示全文字数占比");
  if (!stats.sections.length) {
    destination.replaceChildren(element("p", "保存带有标题的 Word 稿件后，可以在此查看章节字数。", "empty-message"));
    return;
  }
  const documents = new Map();
  destination.replaceChildren();
  for (const section of stats.sections) {
    const filename = section.document || "论文";
    if (!documents.has(filename)) {
      const group = element("div", "", "document-group");
      group.append(element("h3", filename));
      documents.set(filename, group);
      destination.append(group);
    }
    const row = element("div", "", "section-entry");
    row.dataset.level = section.level;
    const line = element("div", "", "section-line");
    const name = section.name || "正文";
    const target = section.target;
    const sectionWords = target == null ? words(section.total) : format(section.total) + " / " + words(target);
    line.append(element("span", name), element("span", sectionWords, "section-value"));
    const ratio = element("progress");
    ratio.max = target ?? Math.max(stats.total, 1);
    ratio.value = section.total;
    ratio.setAttribute("aria-label", target == null ? name + "占全文字数的比例" : name + "字数目标完成度");
    row.append(line, ratio);
    documents.get(filename).append(row);
  }
}

async function loadReport() {
  const requestId = ++reportRequest;
  const container = byId("report-content");
  const selection = daySelect.value;
  if (!selection) {
    container.removeAttribute("aria-busy");
    container.replaceChildren(element("p", "日报生成后会出现在这里。也可以从托盘菜单立即生成。", "empty-message"));
    reportDate = "";
    return;
  }
  container.setAttribute("aria-busy", "true");
  try {
    const response = await fetch("/api/reports/" + encodeURIComponent(selection));
    if (!response.ok) throw new Error("report unavailable");
    const html = await response.text();
    if (requestId === reportRequest) {
      // The server renders Markdown with raw HTML disabled.
      container.innerHTML = html;
      reportDate = selection;
    }
  } catch {
    if (requestId === reportRequest) {
      container.replaceChildren(element("p", "这份日报读取失败，请刷新或选择其他日期。", "empty-message"));
      reportDate = "";
    }
  } finally {
    if (requestId === reportRequest) container.removeAttribute("aria-busy");
  }
}

function renderReportOptions(items, reloadReport) {
  const previous = daySelect.value;
  const options = items.map((day) => new Option(day, day));
  daySelect.replaceChildren(...(options.length ? options : [new Option("暂无日报", "")]));
  daySelect.disabled = items.length === 0;
  if (items.includes(previous)) daySelect.value = previous;
  if (reloadReport || daySelect.value !== reportDate) void loadReport();
}

async function loadDashboard(reloadReport = false) {
  if (refresh.disabled) return;
  refresh.disabled = true;
  byId("page-error").hidden = true;
  try {
    const response = await fetch("/api/dashboard");
    if (!response.ok) throw new Error("dashboard unavailable");
    const data = await response.json();
    renderOverview(data);
    renderTrend(data.trend);
    renderSections(data.stats);
    renderReportOptions(data.reports, reloadReport);
  } catch {
    byId("page-error").hidden = false;
    text("runtime-status", "看板数据未更新");
  } finally {
    refresh.disabled = false;
  }
}

daySelect.addEventListener("change", loadReport);
modeSelect.addEventListener("change", renderChart);
refresh.addEventListener("click", () => void loadDashboard(true));
void loadDashboard();
window.setInterval(() => {
  if (!document.hidden) void loadDashboard();
}, 60_000);
