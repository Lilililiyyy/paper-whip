import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { activityAppearance, activityDuration, errorMessage, request } from "./api";
import type {
  ActivityCategory, ActivityCategorySettings, ActivityReview, ActivityReviewItem, ActivityRole, ActivityRule,
  ActivityRuleChange, ActivityRuleChangeResult, ActivityRulePreview, ActivityRuleTarget,
} from "./api";
import { ChevronDown, Plus, SlidersHorizontal, Trash2 } from "./icons";
import { Feedback, Spinner } from "./shared";

const roleLabels: Record<ActivityRole, string> = {
  writing: "跟踪稿件", work: "正常工作", neutral: "仅记录", distraction: "摸鱼时提醒",
};
const targetLabels = { app: "整款软件", domain: "整个网站", title: "窗口标题" };
const emptyTarget: ActivityRuleTarget = { kind: "app", value: "" };
const protectedGroups = new Set(["writing", "slacking"]);
const familiarApps = new Map(Object.entries({
  winword: "Word", word: "Word", wps: "WPS", "wps office": "WPS", ksoqing: "WPS", wpscloudsvr: "WPS",
  wpspdf: "WPS PDF", et: "WPS 表格", wpp: "WPS 演示", powerpnt: "PowerPoint", excel: "Excel",
  explorer: "文件资源管理器", edge: "Microsoft Edge", msedge: "Microsoft Edge", "microsoft edge": "Microsoft Edge",
  chrome: "Google Chrome", "google chrome": "Google Chrome", brave: "Brave", "brave browser": "Brave", arc: "Arc",
  cursor: "Cursor", "t3 code": "T3 Code", "t3 code (beta)": "T3 Code", antigravity: "Antigravity", codex: "Codex",
  code: "VS Code", vscode: "VS Code", weixin: "微信", wechat: "微信", wechatappex: "微信小程序", weixinappex: "微信小程序",
  wechatapp: "微信", wechatapphost: "微信", qq: "QQ", qqnt: "QQ", tim: "TIM", steam: "Steam", steamwebhelper: "Steam",
  origin: "Origin", origin64: "Origin", originpro: "Origin", zotero: "Zotero", kisssoft: "KISSsoft", kisssys: "KISSsys",
  masta: "MASTA", smartmasta: "MASTA", romax: "Romax", romaxdesigner: "Romax", etagear: "ETAGEAR",
}));
const preferredPreviews: Record<string, string[]> = {
  office: ["Word", "Excel", "PowerPoint", "WPS", "Origin"],
  transmission: ["KISSsoft", "KISSsys", "MASTA", "Romax", "ETAGEAR"],
  development: ["T3 Code", "Codex", "Antigravity", "VS Code", "Cursor"],
  browser: ["Google Chrome", "Microsoft Edge", "夸克", "Brave", "Arc"],
  slacking: ["微信", "QQ", "TIM", "Steam", "抖音"],
};

function appName(app: string) {
  return app.split(/[\\/]/).at(-1)?.trim().replace(/\.exe$/i, "") ?? "";
}

function appKey(app: string) { return appName(app).toLowerCase(); }
function displayApp(app: string) { return familiarApps.get(appKey(app)) ?? appName(app); }

function previewApps({ id, apps }: ActivityCategory) {
  const names = new Set(apps.map(displayApp));
  const preferred = preferredPreviews[id]?.filter((name) => names.has(name)) ?? [];
  return [...new Set([...preferred, ...names])];
}

function targetKey(target: ActivityRuleTarget) {
  return JSON.stringify([target.kind, target.value.toLowerCase(), target.scope?.kind, target.scope?.value.toLowerCase()]);
}

function describeTarget(target: ActivityRuleTarget) {
  if (target.kind === "app") return `软件「${appName(target.value)}」`;
  if (target.kind === "domain") return `网站「${target.value}」`;
  const scope = target.scope;
  const where = scope?.kind === "app" ? `「${appName(scope.value)}」里` : scope ? `「${scope.value}」网站里` : "";
  return `${where}标题包含「${target.value}」`;
}

type AppUsage = {
  app: string;
  seconds: number;
  unknownSeconds: number;
  categories: Set<string>;
  activities: ActivityReviewItem[];
};

function appUsage(review: ActivityReview | null) {
  const apps = new Map<string, AppUsage>();
  for (const activity of review?.activities ?? []) {
    const key = appKey(activity.app);
    if (!key || activity.source.kind === "tracked" || activity.category === "afk") continue;
    let usage = apps.get(key);
    if (!usage) {
      usage = { app: activity.app, seconds: 0, unknownSeconds: 0, categories: new Set(), activities: [] };
      apps.set(key, usage);
    }
    usage.seconds += activity.seconds;
    if (activity.category === "unknown") usage.unknownSeconds += activity.seconds;
    usage.categories.add(activity.category);
    usage.activities.push(activity);
  }
  return [...apps.values()];
}

function replaceCategory(categories: ActivityCategory[], updated: ActivityCategory) {
  const apps = new Set(updated.apps.map(appKey));
  const others = categories.map((category) => category.id === updated.id ? updated
    : { ...category, apps: category.apps.filter((app) => !apps.has(appKey(app))) });
  return categories.some(({ id }) => id === updated.id) ? others : [...others, updated];
}

function CategoryLabel({ id, categories }: { id: string; categories: ActivityCategory[] }) {
  const { name, color } = activityAppearance(id, categories);
  return <span className="rule-category-label"><i style={{ backgroundColor: color }} aria-hidden="true" /><span>{id === "unknown" ? "待归类" : name}</span></span>;
}

function CategoryOptions({ categories }: { categories: ActivityCategory[] }) {
  return <>{categories.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}</>;
}

function AppTags({ apps, onChange }: { apps: string[]; onChange: (apps: string[]) => void }) {
  const [value, setValue] = useState("");
  function add() {
    const additions = new Map(apps.map((app) => [appKey(app), app]));
    for (const input of value.split(/[\n,，]/)) {
      const app = input.trim();
      const key = appKey(app);
      if (key && !additions.has(key)) additions.set(key, app);
    }
    onChange([...additions.values()]);
    setValue("");
  }

  return <div className="category-app-editor">
    <div>
      <label htmlFor="category-app-name">软件名称</label>
      <div className="category-app-field">
        <input id="category-app-name" value={value} maxLength={400} placeholder="如 Origin.exe" onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && value.trim()) {
              event.preventDefault();
              add();
            }
          }} />
        <button className="secondary" type="button" disabled={!value.trim()} onClick={add}><Plus size={14} />添加</button>
      </div>
    </div>
    {apps.length > 0 && <ul className="category-app-tags" aria-label="已归入的软件">
      {apps.map((app) => <li key={appKey(app)}>{appName(app)}
        <button type="button" aria-label={`移除 ${appName(app)}`} onClick={() => onChange(apps.filter((item) => item !== app))}>×</button>
      </li>)}
    </ul>}
  </div>;
}

function parseLines(text: string) {
  return [...new Set(text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean))];
}

function CategoryEditor({ initial, isNew, onCancel, onSave }: {
  initial: ActivityCategory;
  isNew: boolean;
  onCancel: () => void;
  onSave: (category: ActivityCategory) => void;
}) {
  const [draft, setDraft] = useState(initial);
  const [keywords, setKeywords] = useState(initial.title_keywords.join("\n"));
  const [domains, setDomains] = useState(initial.domains.join("\n"));
  const nameInput = useRef<HTMLInputElement>(null);

  useEffect(() => nameInput.current?.focus(), []);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (draft.name.trim()) onSave({ ...draft, name: draft.name.trim(), title_keywords: parseLines(keywords), domains: parseLines(domains) });
  }

  return <form className="category-editor" onSubmit={submit} aria-label={isNew ? "新建分类" : `编辑${initial.name}`}>
    <div className="category-editor-meta">
      <label>分类名称<input ref={nameInput} value={draft.name} required maxLength={24}
        onChange={(event) => setDraft({ ...draft, name: event.target.value })} /></label>
      <label>分类颜色<input type="color" value={draft.color} onChange={(event) => setDraft({ ...draft, color: event.target.value })} /></label>
      <label>用途<select value={draft.role} disabled={draft.id === "writing"}
        onChange={(event) => setDraft({ ...draft, role: event.target.value as ActivityRole })}>
        {Object.entries(roleLabels).filter(([role]) => role === "writing" ? draft.id === "writing" : draft.id !== "writing")
          .map(([role, label]) => <option key={role} value={role}>{label}</option>)}
      </select></label>
    </div>
    {draft.id === "writing" ? <p className="hint">跟踪稿件自动归入此类。其他 Word 文档可以归到任意软件分类。</p> : <>
      <AppTags apps={draft.apps} onChange={(apps) => setDraft({ ...draft, apps })} />
      <details className="category-exceptions">
        <summary>窗口标题和网站例外</summary>
        <p className="hint">每行填写一项。命中关键词或网站时优先归到此类。</p>
        <div className="fields duo">
          <label>窗口标题关键词<textarea value={keywords} rows={3} placeholder="如 项目周会" onChange={(event) => setKeywords(event.target.value)} /></label>
          <label>网站域名<textarea value={domains} rows={3} placeholder="如 zotero.org" onChange={(event) => setDomains(event.target.value)} /></label>
        </div>
      </details>
    </>}
    <div className="horizontal-actions">
      <button type="submit" className="primary" disabled={!draft.name.trim()}>{isNew ? "创建分类" : "保存分类"}</button>
      <button type="button" className="secondary" onClick={onCancel}>取消</button>
    </div>
  </form>;
}

function RuleForm({ initial, suggested, categories, onChoose }: {
  initial?: ActivityRule;
  suggested?: ActivityRuleTarget;
  categories: ActivityCategory[];
  onChoose: (change: ActivityRuleChange) => void;
}) {
  const [target, setTarget] = useState<ActivityRuleTarget>(initial ?? suggested ?? emptyTarget);
  const [category, setCategory] = useState(initial?.category ?? categories[0]?.id ?? "");
  const scope = target.scope;
  const valid = target.value.trim() && category && (!scope || scope.value.trim());

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid) return;
    const rule = { kind: target.kind, value: target.value.trim(), scope: scope ? { ...scope, value: scope.value.trim() } : undefined, category };
    onChoose({ rule, previous: initial });
  }

  return <form className="rule-correction" onSubmit={submit}>
    <div className="rule-edit-fields">
      <label>匹配方式<select value={target.kind} onChange={(event) => setTarget({ kind: event.target.value as ActivityRuleTarget["kind"], value: "" })}>
        {Object.entries(targetLabels).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
      </select></label>
      <label>{target.kind === "app" ? "软件名称" : target.kind === "domain" ? "网站域名" : "标题关键词"}
        <input value={target.value} required maxLength={400} onChange={(event) => setTarget({ ...target, value: event.target.value })} />
      </label>
      <label>归入分类<select value={category} onChange={(event) => setCategory(event.target.value)}>
        {initial && !categories.some(({ id }) => id === initial.category) && <option value={initial.category}>旧规则 · {activityAppearance(initial.category).name}</option>}
        <CategoryOptions categories={categories} />
      </select></label>
      {target.kind === "title" && <>
        <label>适用范围<select value={scope?.kind ?? ""} onChange={(event) => {
          const kind = event.target.value;
          setTarget({ ...target, scope: kind === "app" || kind === "domain" ? { kind, value: "" } : undefined });
        }}>
          <option value="">全部软件和网站</option>
          <option value="app">指定软件</option>
          <option value="domain">指定网站</option>
        </select></label>
        {scope && <label>{scope.kind === "app" ? "指定软件的名称" : "指定网站的域名"}
          <input value={scope.value} maxLength={400} required onChange={(event) => setTarget({ ...target, scope: { ...scope, value: event.target.value } })} />
        </label>}
      </>}
    </div>
    <button type="submit" className="secondary align-start" disabled={!valid}>{scope ? "保存规则" : "查看影响范围"}</button>
  </form>;
}

type Notice = { text: string; error?: boolean; token?: string };
type PreviewState = { change: ActivityRuleChange; impact: ActivityRulePreview };

function RuleImpact({ prepared, categories, busy, onConfirm, onCancel }: {
  prepared: PreviewState;
  categories: ActivityCategory[];
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { change, impact } = prepared;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  if (!change.rule) return null;

  return <section className="rule-impact" aria-labelledby="rule-impact-title">
    <h3 id="rule-impact-title" ref={heading} tabIndex={-1}>确认影响范围</h3>
    <p>{describeTarget(change.rule)}归入「{activityAppearance(change.rule.category, categories).name}」。更具体的规则优先。</p>
    <p className="muted">{!impact.available ? "暂时无法读取今日活动。"
      : impact.changed_count ? `今天将重新归类 ${impact.changed_count} 项活动，合计 ${activityDuration(impact.changed_seconds)}。`
      : impact.matched_count ? "今天匹配的活动已经归在这类。"
      : "这条规则将用于以后匹配的活动。"}</p>
    {impact.examples.length > 0 && <ul className="rule-impact-examples">
      {impact.examples.map((example, index) => <li key={index}>
        <span>{example.title || example.domain || example.app}</span>
        <span>{activityAppearance(example.category, categories).name} → {activityAppearance(example.next_category, categories).name}</span>
      </li>)}
    </ul>}
    <div className="horizontal-actions">
      <button type="button" className="primary" onClick={onConfirm} disabled={busy}>确认保存</button>
      <button type="button" className="secondary" onClick={onCancel} disabled={busy}>返回修改</button>
    </div>
  </section>;
}

export function ActivityRulesPanel({ active, date, activityRevision, onRulesChange, onBusy, children }: {
  active: boolean;
  date?: string;
  activityRevision?: number;
  onRulesChange: (rules: ActivityRule[]) => void;
  onBusy: (busy: boolean) => void;
  children: ReactNode;
}) {
  const [settings, setSettings] = useState<ActivityCategorySettings | null>(null);
  const [review, setReview] = useState<{ date?: string; data: ActivityReview } | null>(null);
  const [loading, setLoading] = useState(false);
  const [readError, setReadError] = useState("");
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [filter, setFilter] = useState<"all" | "unknown">("all");
  const [search, setSearch] = useState("");
  const [rowLimit, setRowLimit] = useState(6);
  const [chosenApp, setChosenApp] = useState("");
  const [exception, setException] = useState("");
  const [editing, setEditing] = useState<ActivityCategory | null>(null);
  const [deleting, setDeleting] = useState<ActivityCategory | null>(null);
  const [destination, setDestination] = useState("");
  const [editingRule, setEditingRule] = useState("");
  const [prepared, setPrepared] = useState<PreviewState | null>(null);
  const inFlight = useRef(false);
  const previewOpener = useRef<HTMLElement | null>(null);
  const activity = review?.date === date ? review?.data ?? null : null;
  const apps = useMemo(() => appUsage(activity), [activity]);

  useEffect(() => {
    if (!active) return;
    const abort = new AbortController();
    setLoading(true);
    setReadError("");
    const showError = (error: unknown) => { if (!abort.signal.aborted) setReadError(errorMessage(error)); };
    void request<ActivityCategorySettings>("/api/activity/categories", "GET", undefined, abort.signal)
      .then((config) => { if (!abort.signal.aborted) setSettings(config); }).catch(showError);
    void request<ActivityReview>("/api/activity/review", "GET", undefined, abort.signal)
      .then((data) => { if (!abort.signal.aborted) setReview({ date, data }); }).catch(showError)
      .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [active, date, activityRevision, reload]);

  const categories = settings?.categories ?? [];
  const assignable = categories.filter(({ id }) => id !== "writing");
  const rules = settings?.rules ?? [];
  const isNew = Boolean(editing && !categories.some(({ id }) => id === editing.id));
  const query = search.trim().toLowerCase();
  const appRows = apps
    .filter((app) => (filter === "all" || app.unknownSeconds > 0) && [appKey(app.app), displayApp(app.app).toLowerCase()].some((name) => name.includes(query)))
    .sort((left, right) => filter === "unknown" ? right.unknownSeconds - left.unknownSeconds : right.seconds - left.seconds);
  const unknownCount = apps.filter((app) => app.unknownSeconds > 0).length;

  async function operate(task: () => Promise<void>) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    onBusy(true);
    try { await task(); }
    catch (error) {
      setNotice((prior) => ({ text: errorMessage(error), error: true, token: prior?.token }));
      setReload((value) => value + 1);
    } finally {
      inFlight.current = false;
      setBusy(false);
      onBusy(false);
    }
  }

  function update(result: ActivityCategorySettings, text: string, token?: string) {
    setSettings(result);
    setNotice({ text, token });
    setReload((value) => value + 1);
    onRulesChange(result.rules);
  }

  async function saveCategories(next: ActivityCategory[], message: string, options?: { reassign?: Record<string, string>; assign_app?: string }) {
    if (!settings) return;
    const result = await request<ActivityCategorySettings>("/api/activity/categories", "POST",
      { categories: next, revision: settings.revision, ...options });
    setEditing(null);
    setDeleting(null);
    setChosenApp("");
    setException("");
    update(result, message);
  }

  function assign(app: string, category: ActivityCategory) {
    const updated = { ...category, apps: [...category.apps.filter((item) => appKey(item) !== appKey(app)), app] };
    void operate(() => saveCategories(replaceCategory(categories, updated), `已将 ${displayApp(app)} 归入「${category.name}」。`, { assign_app: app }));
  }

  function addCategory() {
    setDeleting(null);
    setEditing({ id: `group-${crypto.randomUUID()}`.slice(0, 40), name: "", color: "#447e99", role: "work",
      apps: [], domains: [], title_keywords: [] });
  }

  function deleteCategory(category: ActivityCategory) {
    const kept = categories.filter(({ id }) => id !== category.id);
    const reassign = destination ? { [category.id]: destination } : undefined;
    void operate(() => saveCategories(kept, `已删除「${category.name}」。`, { reassign }));
  }

  async function applyRule(change: ActivityRuleChange) {
    if (!settings) return;
    const result = await request<ActivityRuleChangeResult>("/api/activity/rules/change", "POST", change);
    setPrepared(null);
    setEditingRule("");
    setException("");
    update({ ...settings, rules: result.rules }, change.rule ? "已保存规则。" : "已删除规则。", result.undo_token ?? undefined);
  }

  function chooseRule(change: ActivityRuleChange) {
    if (!change.rule || change.rule.scope) {
      void operate(() => applyRule(change));
      return;
    }
    previewOpener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    void operate(async () => {
      const impact = await request<ActivityRulePreview>("/api/activity/rules/preview", "POST", change);
      setPrepared({ change, impact });
    });
  }

  function undo(token: string) {
    if (!settings) return;
    void operate(async () => {
      const result = await request<{ rules: ActivityRule[] }>("/api/activity/rules/undo", "POST", { token });
      update({ ...settings, rules: result.rules }, "已撤销上次规则修改。");
    });
  }

  return <section className="panel form-stack settings-paper activity-rule-panel" aria-labelledby="activity-rule-heading">
    <div className="panel-head">
      <h2 id="activity-rule-heading"><SlidersHorizontal size={19} />活动分类</h2>
      <p>按软件归类。选择「摸鱼时提醒」的分类可触发提醒。</p>
    </div>
    {notice && <div className="rule-operation-notice">
      <Feedback text={notice.text} error={notice.error} />
      {notice.token && <button type="button" className="text-button" disabled={busy || Boolean(prepared)}
        onClick={() => { if (notice.token) undo(notice.token); }}>撤销</button>}
    </div>}
    {prepared && <RuleImpact prepared={prepared} categories={categories} busy={busy}
      onConfirm={() => void operate(() => applyRule(prepared.change))}
      onCancel={() => { setPrepared(null); window.requestAnimationFrame(() => previewOpener.current?.focus()); }} />}
    {readError && <Feedback text={readError} error />}
    <fieldset className="category-workspace" disabled={busy || Boolean(prepared)}>
      <section className="category-quick" aria-labelledby="category-quick-title" aria-busy={loading}>
        <div className="category-section-head">
          <h3 id="category-quick-title">今日常用软件</h3>
          <button type="button" className="text-button" disabled={loading} onClick={() => setReload((value) => value + 1)}>刷新</button>
        </div>
        <div className="rule-list-toolbar">
          <div className="rule-filters" role="group" aria-label="软件筛选">
            <button type="button" aria-pressed={filter === "all"} onClick={() => { setFilter("all"); setRowLimit(6); }}>全部</button>
            <button type="button" aria-pressed={filter === "unknown"} onClick={() => { setFilter("unknown"); setRowLimit(6); }}>
              待归类{activity?.available && <span>{unknownCount}</span>}
            </button>
          </div>
          <input type="search" aria-label="搜索今日软件" placeholder="搜索软件" value={search}
            onChange={(event) => { setSearch(event.target.value); setRowLimit(6); }} />
        </div>
        {loading && !activity && <p className="hint rule-loading"><Spinner />读取今日软件活动</p>}
        {activity && !activity.available && <p className="empty">暂时无法读取 ActivityWatch 记录。</p>}
        {activity?.available && (appRows.length ? <ul className="category-app-rows" aria-label="今日常用软件">
          {appRows.slice(0, rowLimit).map((usage) => {
            const key = appKey(usage.app);
            const open = chosenApp === key;
            const visibleCategories = [...usage.categories];
            const current = categories.find(({ apps }) => apps.some((app) => appKey(app) === key));
            const priorOverride = rules.find((rule) => rule.kind === "app" && appKey(rule.value) === key);
            const suggestions = usage.activities.flatMap(({ suggested_rule, title, domain }) =>
              suggested_rule && suggested_rule.kind !== "app" ? [{ target: suggested_rule, label: title || domain || suggested_rule.value }] : []).slice(0, 5);
            const selectedTarget = suggestions.find(({ target }) => targetKey(target) === exception)?.target;
            return <li key={key}>
              <div className="category-app-row">
                <strong title={usage.app}>{displayApp(usage.app)}</strong>
                <span className="rule-record-time">{activityDuration(filter === "unknown" ? usage.unknownSeconds : usage.seconds)}</span>
                <div className="category-app-current">
                  {visibleCategories.length === 1 ? <CategoryLabel id={visibleCategories[0]} categories={categories} />
                    : <span className="muted" title={visibleCategories.map((id) => activityAppearance(id, categories).name).join("、")}>多种活动</span>}
                </div>
                <button type="button" className="secondary rule-edit-trigger" disabled={!settings} aria-expanded={open}
                  onClick={() => { setChosenApp(open ? "" : key); setException(""); }}>{open ? "收起" : "改分类"}<ChevronDown size={13} /></button>
              </div>
              {open && <div className="rule-correction">
                <p className="hint">为 {displayApp(usage.app)} 设置默认分类。网站和窗口标题规则优先。</p>
                <div className="rule-category-actions" aria-label="选择软件分类">
                  {assignable.map((category) => <button type="button" className="secondary" key={category.id}
                    aria-label={`归入${category.name}`} disabled={current?.id === category.id && (!priorOverride || priorOverride.category === category.id)}
                    onClick={() => assign(usage.app, category)}><CategoryLabel id={category.id} categories={categories} /></button>)}
                </div>
                {suggestions.length > 0 && <details className="category-exceptions">
                  <summary>只调整某个窗口或网站</summary>
                  <div className="rule-category-actions">
                    {suggestions.map(({ target, label }) => <button type="button" className="text-button category-suggestion"
                      title={label} key={targetKey(target) + label} onClick={() => setException(targetKey(target))}>{label}</button>)}
                  </div>
                  {selectedTarget && <RuleForm key={exception} suggested={selectedTarget} categories={assignable} onChoose={chooseRule} />}
                </details>}
              </div>}
            </li>;
          })}
        </ul> : <p className="empty">{query ? "没有找到匹配的软件。" : filter === "unknown" ? "今天的软件活动都已归类。" : "今天还没有软件活动记录。"}</p>)}
        {appRows.length > rowLimit && <button type="button" className="text-button align-start" onClick={() => setRowLimit((value) => value + 12)}>查看更多软件</button>}
      </section>

      {settings && <section className="category-collection" aria-labelledby="category-collection-title">
        <div className="category-section-head">
          <h3 id="category-collection-title">分类管理</h3>
          <button type="button" className="secondary" onClick={addCategory}><Plus size={15} />新建分类</button>
        </div>
        {isNew && editing && <CategoryEditor key={editing.id} initial={editing} isNew onCancel={() => setEditing(null)}
          onSave={(category) => void operate(() => saveCategories(replaceCategory(categories, category), `已创建「${category.name}」。`))} />}
        <div className="category-group-grid">
          {categories.map((category) => {
            const { id, name, color, role, apps, title_keywords, domains } = category;
            const editingGroup = editing?.id === id;
            const deletingGroup = deleting?.id === id;
            const hasRules = rules.some((rule) => rule.category === id || (id === "office" && ["research", "routine"].includes(rule.category)));
            const displayApps = previewApps(category);
            return <article className="category-group" key={id} style={{ borderInlineStartColor: color }} data-open={editingGroup || deletingGroup}>
              <header>
                <h4>{name}</h4>
                <span>{roleLabels[role]}</span>
              </header>
              {id === "writing" ? <p className="hint">当前跟踪的 Word 文档</p> : <div className="category-group-details">
                {apps.length ? <ul className="category-app-tags" aria-label={`${name}软件`}>
                  {displayApps.slice(0, 5).map((app) => <li key={app}>{app}</li>)}
                  {displayApps.length > 5 && <li className="category-app-extra">+{displayApps.length - 5}</li>}
                </ul> : <p className="hint">尚未添加软件</p>}
                {title_keywords.length + domains.length > 0 && <p className="hint">{title_keywords.length + domains.length} 个标题或网站例外</p>}
              </div>}
              <div className="category-group-actions">
                <button type="button" className="text-button" aria-label={editingGroup ? `收起${name}` : `编辑${name}`} aria-expanded={editingGroup}
                  onClick={() => { setDeleting(null); setEditing(editingGroup ? null : category); }}>{editingGroup ? "收起" : "编辑"}</button>
                {!protectedGroups.has(id) && <button type="button" className="icon-button remove" aria-label={`删除${name}`}
                  onClick={() => { setEditing(null); setDestination(""); setDeleting(deletingGroup ? null : category); }}><Trash2 size={15} /></button>}
              </div>
              {editingGroup && <CategoryEditor initial={editing} isNew={false} onCancel={() => setEditing(null)}
                onSave={(updated) => void operate(() => saveCategories(replaceCategory(categories, updated), `已保存「${updated.name}」。`))} />}
              {deletingGroup && <div className="category-editor">
                <p>删除「{name}」后，其中的软件将按其他匹配规则重新归类。</p>
                {hasRules && <label>现有单独规则转入
                  <select value={destination} onChange={(event) => setDestination(event.target.value)}>
                    <option value="" disabled>选择分类</option>
                    <CategoryOptions categories={assignable.filter((item) => item.id !== id)} />
                  </select>
                </label>}
                <div className="horizontal-actions">
                  <button type="button" className="secondary category-delete" disabled={hasRules && !destination}
                    onClick={() => deleteCategory(category)}>确认删除</button>
                  <button type="button" className="secondary" onClick={() => setDeleting(null)}>取消</button>
                </div>
              </div>}
            </article>;
          })}
        </div>
      </section>}

      <details className="advanced-settings activity-rule-advanced">
        <summary>高级匹配设置{rules.length > 0 && ` · ${rules.length} 条单独规则`}</summary>
        {settings && <div className="category-advanced-body">
          <details className="category-exceptions">
            <summary>手动添加单独规则</summary>
            <RuleForm categories={assignable} onChoose={chooseRule} />
          </details>
          {rules.length > 0 && <ul className="rule-record-list" aria-label="已保存的单独规则">
            {rules.map((rule) => {
              const key = targetKey(rule);
              return <li key={key}>
                <div className="rule-record-row">
                  <strong className="rule-record-label">{describeTarget(rule)}</strong>
                  <CategoryLabel id={rule.category} categories={categories} />
                  <div className="rule-operations">
                    <button type="button" className="text-button" aria-expanded={editingRule === key}
                      onClick={() => setEditingRule(editingRule === key ? "" : key)}>{editingRule === key ? "收起" : "编辑"}</button>
                    <button type="button" className="icon-button remove" aria-label={`删除规则 ${describeTarget(rule)}`}
                      onClick={() => chooseRule({ rule: null, previous: rule })}><Trash2 size={15} /></button>
                  </div>
                </div>
                {editingRule === key && <RuleForm initial={rule} categories={assignable} onChoose={chooseRule} />}
              </li>;
            })}
          </ul>}
        </div>}
        {children}
      </details>
    </fieldset>
  </section>;
}
