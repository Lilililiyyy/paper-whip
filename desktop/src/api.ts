import { useCallback, useEffect, useState } from "react";

export type Category = string;
export type ActivityRole = "writing" | "work" | "neutral" | "distraction";
export type ActivityCategory = {
  id: Category;
  name: string;
  color: string;
  role: ActivityRole;
  apps: string[];
  title_keywords: string[];
  domains: string[];
};
export type ActivityCategorySettings = { categories: ActivityCategory[]; revision: number; rules: ActivityRule[] };

type ActivityAppearance = Pick<ActivityCategory, "id" | "name" | "color">;
const legacyActivityCategories: ActivityAppearance[] = [
  { id: "writing", name: "写作", color: "#398e80" },
  { id: "research", name: "科研", color: "#7374c9" },
  { id: "routine", name: "日常", color: "#a67bb6" },
  { id: "slacking", name: "分心", color: "#bd6474" },
  { id: "afk", name: "离开", color: "#8692ab" },
  { id: "unknown", name: "其他", color: "#aeaed2" },
];

export function activityAppearance(id: Category, categories?: ActivityCategory[]): ActivityAppearance {
  return categories?.find((category) => category.id === id)
    ?? legacyActivityCategories.find((category) => category.id === id)
    ?? { id, name: id, color: "#929bb6" };
}

export function activityLegend(categories?: ActivityCategory[]) {
  return categories ?? legacyActivityCategories;
}
export type Presentation = { privacy: boolean; quiet: boolean; sound: "off" | "tap" | "chime" };
export type Alert = { can_correct?: boolean; id: string | number; severity: "light" | "strong" | "word"; title: string; message: string; at: string };
export type OutlineTask = { title: string; level: number; done: boolean };
type MediaTargets = { target_images: number; target_tables: number };
export type Chapter = MediaTargets & { title: string; match_terms: string[]; target_words: number; deadline: string | null; points: string[]; tasks: OutlineTask[] };
export type DraftInput = { topic: string; paper_type: string; target_words: number; target_images: number | null; target_tables: number | null; deadline: string; notes: string };
export type Plan = DraftInput & MediaTargets & { chapters: Chapter[] };
export type Goal = {
  target: number | null; deadline: string | null; current: number; previous: number;
  delta: number; completion: number | null; days_to_deadline: number | null;
  daily_goal: number | null; shortfall: number | null; next_daily_goal: number | null;
};
export type ProductionKind = "words" | "images" | "tables";
export const productionKinds = [
  { key: "words", label: "文字", unit: "字" },
  { key: "images", label: "图片", unit: "张" },
  { key: "tables", label: "表格", unit: "个" },
] as const;
export type ProductionMetric = {
  target: number | null; current: number; previous: number; delta: number;
  daily_goal: number | null; today: number | null; overall: number | null;
};
export type ProductionProgress = { today: number | null; overall: number | null; metrics: Record<ProductionKind, ProductionMetric> };
export type ProductionDay = { date: string; words: number; images: number; tables: number; snapshots: number; today: number | null };
export type ActivityDay = { date: string; seconds: Record<Category, number>; supervised_seconds: number };
export type ActivityHistory = { available: boolean; days: ActivityDay[]; activity_categories?: ActivityCategory[] };

export type ChapterProgress = Pick<Chapter, "title" | "target_words" | "target_images" | "target_tables" | "deadline" | "points"> & {
  tasks?: OutlineTask[];
  current_words: number; current_images: number; current_tables: number; matched: string[] | boolean;
};
export type Dashboard = {
  date: string;
  goal: Goal;
  production: ProductionProgress;
  paper_file: string | null;
  directory_mode?: boolean;
  document_id: string | null;
  stats: { total: number; chinese: number; english: number; tables: number; images: number; equations: number; sections: Array<{ name: string; path: string; total: number; level: number; images?: number; tables?: number; target?: number | null }> };
  chapters: ChapterProgress[];
  focus: Record<Category, number>;
  last_snapshot: string | null;
  trend: Array<{ date: string; delta: number | null; current: number | null; daily_goal: number | null; days_to_deadline: number | null }>;
  reports: string[];
  reports_revision: string | null;
  activity_revision?: number;
  activity_categories?: ActivityCategory[];
  aw_timeline: string;
  status: {
    presentation?: Presentation;
    activity_available: boolean | null; browser_available: boolean; category: Category; last_poll: string | null;
    supervision_enabled: boolean; supervision_revision: number; alert: Alert | null;
    summary_state: "pending" | "ready" | "error" | null;
  } | null;
};

export type ActivityRuleScope = { kind: "app" | "domain"; value: string };
export type ActivityRuleTarget = { kind: "app" | "domain" | "title"; value: string; scope?: ActivityRuleScope | null };
export type ActivityRule = ActivityRuleTarget & { category: Category };
type ActivityRecord = { app: string; title: string; domain: string | null; category: Category; seconds: number; at: string };
export type ActivityReviewItem = ActivityRecord & {
  source: { kind: "tracked" | "custom" | "default" | "unknown"; rule?: ActivityRule };
  suggested_rule: ActivityRuleTarget | null;
};
export type ActivityReview = { available: boolean; browser_available: boolean; activities: ActivityReviewItem[] };
export type ActivityRuleChange = { rule: ActivityRule | null; previous?: ActivityRule };
export type ActivityRulePreview = {
  available: boolean;
  matched_count: number;
  matched_seconds: number;
  changed_count: number;
  changed_seconds: number;
  examples: (ActivityRecord & { next_category: Category })[];
};
export type ActivityRuleChangeResult = { rules: ActivityRule[]; undo_token: string | null };

export type Settings = {
  directory_mode: boolean; paper_dir: string | null; excluded_dirs: string[];
  paper_file: string | null; llm_base_url: string; llm_model: string; llm_key_configured: boolean;
  persona: string; llm_timeout: number; aw_url: string; aw_hostname: string | null; timezone: string;
  privacy_mode: "diff" | "metadata_only"; share_activity_titles: boolean; redact_keywords: string[]; redact_patterns: string[];
  excludes: string[]; research_patterns: string[]; slack_patterns: string[]; writing_apps: string[]; message_apps: string[];
  activity_rules: ActivityRule[];
  light_minutes: number; strong_minutes: number; word_reminder_minutes: number;
  cooldown_minutes: number; message_grace_minutes: number;
  debounce_seconds: number; poll_seconds: number; max_diff_chars: number; backfill_days: number;
  webhook_kind: string | null; webhook_configured: boolean; toast_enabled: boolean;
};

export type SettingsPatch = Partial<Omit<Settings, "llm_key_configured" | "webhook_configured">> & {
  llm_api_key?: string | null; webhook_url?: string | null;
};

type NativeBridge = {
  core: { invoke: <T>(command: string, args?: Record<string, unknown>) => Promise<T> };
  event?: { listen: <T>(name: string, handler: (event: { payload: T }) => void) => Promise<() => void> };
};

const tauri = (window as Window & { __TAURI__?: NativeBridge }).__TAURI__;
export const native = tauri?.core;
export const nativeEvents = tauri?.event;

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

async function readResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const message = await response.json().catch(() => ({}));
    const detail = message.detail;
    if (typeof detail === "string") throw new Error(detail);
    if (detail && typeof detail.message === "string") throw new Error(detail.message);
    if (Array.isArray(detail)) {
      const summary = detail.map((item) => item.msg).filter(Boolean).join("；");
      if (summary) throw new Error(summary);
    }
    throw new Error(`请求失败（${response.status}）`);
  }
  return response.json();
}

export async function request<T>(path: string, method = "GET", body?: unknown, signal?: AbortSignal, context?: Record<string, string>): Promise<T> {
  return readResponse(await fetch(path, {
    method,
    headers: method === "GET" ? context : { "Content-Type": "application/json", "X-Paper-Whip": "1", ...context },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  }));
}

export async function importOutline(file: File, context?: Record<string, string>) {
  return readResponse<{ chapters: Pick<Chapter, "title" | "match_terms" | "tasks">[]; warnings: string[] }>(
    await fetch("/api/plan/import", {
      method: "POST",
      headers: { "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "X-Paper-Whip": "1", ...context },
      body: file,
    }),
  );
}

export type Action = "snapshot" | "summary";

export function control(action: Action) {
  return request<{ ok: boolean }>(`/api/control/${action}`, "POST", {});
}

export function setSupervision(enabled: boolean) {
  return request<{ ok: boolean }>("/api/control/supervision", "POST", { enabled });
}

type ForegroundUpdate = { type: "foreground"; category: Category | null };

export function useDashboard(watchForeground = false) {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [foreground, setForeground] = useState<Category | null>(null);
  const [offline, setOffline] = useState(false);
  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await request<Dashboard>("/api/dashboard", "GET", undefined, signal);
      setDashboard(data);
      setOffline(false);
    } catch {
      if (!signal?.aborted) setOffline(true);
    }
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    void refresh(abort.signal);

    function connect() {
      const query = watchForeground ? "?foreground=1" : "";
      socket = new WebSocket(`${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/api/live${query}`);
      socket.onmessage = ({ data }) => {
        if (abort.signal.aborted) return;
        try {
          const message = JSON.parse(data) as Dashboard | ForegroundUpdate;
          if ("type" in message) {
            if (watchForeground && message.type === "foreground") setForeground(message.category);
          } else {
            setDashboard(message);
          }
          setOffline(false);
        } catch {
          void refresh(abort.signal);
        }
      };
      socket.onclose = () => {
        if (abort.signal.aborted) return;
        setForeground(null);
        retry = window.setTimeout(connect, 3000);
      };
      socket.onerror = () => { socket?.close(); };
    }

    connect();
    const poll = window.setInterval(() => { if (socket?.readyState !== WebSocket.OPEN) void refresh(abort.signal); }, 7000);
    return () => {
      abort.abort();
      window.clearTimeout(retry);
      window.clearInterval(poll);
      if (socket) socket.onclose = null;
      socket?.close();
    };
  }, [refresh, watchForeground]);

  return { dashboard, foreground: watchForeground ? foreground : null, offline, refresh };
}

export const number = (value: number | null | undefined) => value == null ? "—" : value.toLocaleString("zh-CN");
export const delta = (value: number | null | undefined) => value == null ? "—" : `${value > 0 ? "+" : ""}${number(value)}`;
export const percent = (value: number | null | undefined) => value == null ? "—" : `${Math.round(value * 100)}%`;
export const fileName = (value: string | null | undefined) => value?.split(/[\\/]/).pop() ?? "";

export function activityDuration(seconds: number) {
  if (!seconds) return "0 分";
  if (seconds < 60) return "<1 分";
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} 小时 ${minutes % 60} 分` : `${minutes} 分`;
}

export function dailyGoalSuffix(goal: number | null | undefined) {
  if (goal == null || goal <= 0) return "";
  const amount = goal < 0.01 ? "<0.01" : goal.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
  return ` / ${amount}`;
}

const captureLabels: Record<Category, string> = {
  writing: "正在写作",
  research: "科研辅助",
  routine: "日常活动",
  slacking: "正在分心",
  afk: "暂时离开",
  unknown: "活动未知",
};

export function captureStatus(dashboard: Dashboard | null, offline: boolean, foreground: Category | null) {
  const state = dashboard?.status;
  if (offline) return { label: "服务离线" };
  if (state?.supervision_enabled === false) return { label: "未开启" };
  const category = foreground ?? (state?.activity_available ? state.category : null);
  if (category != null) {
    const appearance = dashboard?.activity_categories?.find(({ id }) => id === category);
    return { label: appearance?.name ?? captureLabels[category] ?? captureLabels.unknown };
  }
  return { label: state?.activity_available === false ? "采集离线" : "等待采集" };
}
