import { useEffect, useRef, useState } from "react";
import { Updates } from "./updates";
import { PhraseSettings } from "./writing";
import { ActivityRulesPanel } from "./activity-rules";
import { Cloud, FolderOpen, Play, Radio, Save, Settings2, Shield, SlidersHorizontal } from "./icons";
import { errorMessage, native, request } from "./api";
import type { ActivityRule, Settings, SettingsPatch } from "./api";
import { Feedback, Spinner } from "./shared";

type Numbers = "light_minutes" | "strong_minutes" | "word_reminder_minutes" | "cooldown_minutes" | "message_grace_minutes" | "debounce_seconds" | "poll_seconds" | "max_diff_chars" | "backfill_days" | "llm_timeout";
type Lists = "redact_keywords" | "redact_patterns" | "excludes" | "excluded_dirs" | "research_patterns" | "slack_patterns" | "writing_apps" | "message_apps";
const advancedRuleKeys = ["research_patterns", "slack_patterns", "writing_apps", "message_apps"] as const;
const autostartPath = "/api/settings/autostart";

type AutostartStatus = { supported: boolean; enabled: boolean };

const sections = [
  { id: "paper-heading", label: "跟踪稿件", icon: FolderOpen },
  { id: "startup-heading", label: "启动", icon: Play },
  { id: "activity-rule-heading", label: "活动分类", icon: SlidersHorizontal },
  { id: "model-heading", label: "云端模型", icon: Cloud },
  { id: "privacy-heading", label: "隐私设置", icon: Shield },
  { id: "reminder-heading", label: "提醒与复盘", icon: Settings2 },
  { id: "phrase-heading", label: "本地语录包", icon: Settings2 },
  { id: "delivery-heading", label: "采集与推送", icon: Radio },
  { id: "updates-heading", label: "更新与反馈", icon: Cloud },
];

function settingsSection(id: string) {
  return document.getElementById(id)?.closest("section");
}

function SettingsIndex({ active }: { active: boolean }) {
  const [current, setCurrent] = useState(sections[0].id);

  useEffect(() => {
    if (!active) return;
    const panels = sections.flatMap(({ id }) => {
      const panel = settingsSection(id);
      return panel ? [{ id, panel }] : [];
    });
    if (!panels.length) return;
    function sync() {
      const atEnd = window.scrollY > 0 && window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 1;
      const edge = parseFloat(getComputedStyle(panels[0].panel).scrollMarginTop);
      // More than one section can fit above the bottom of a tall window.
      if (atEnd) {
        const focused = panels.find(({ panel }) =>
          panel.contains(document.activeElement) && panel.getBoundingClientRect().top >= edge - 1);
        setCurrent((focused ?? panels[panels.length - 1]).id);
        return;
      }
      let index = panels.length - 1;
      while (index > 0 && panels[index].panel.getBoundingClientRect().top > edge + 12) index--;
      setCurrent(panels[index].id);
    }
    // Loading or expanding activity rules can move the sections below them.
    const observer = new ResizeObserver(sync);
    panels.forEach(({ panel }) => observer.observe(panel));
    window.addEventListener("focusin", sync);
    window.addEventListener("scroll", sync);
    window.addEventListener("resize", sync);
    return () => {
      observer.disconnect();
      window.removeEventListener("focusin", sync);
      window.removeEventListener("scroll", sync);
      window.removeEventListener("resize", sync);
    };
  }, [active]);

  function jump(id: string) {
    const panel = settingsSection(id);
    if (!panel) return;
    panel.scrollIntoView({ block: "start" });
    // Continue keyboard navigation from the selected section.
    panel.tabIndex = -1;
    panel.focus({ preventScroll: true });
  }

  return <nav className="settings-index" aria-label="设置分区">
    {sections.map(({ id, label, icon: Icon }) => <button type="button" key={id} aria-controls={id}
      aria-current={current === id ? "location" : undefined} onClick={() => jump(id)}>
      <Icon size={17} />{label}
    </button>)}
    <select aria-label="跳转到设置分区" value={current} onChange={(event) => jump(event.target.value)}>
      {sections.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
    </select>
  </nav>;
}

function AutostartSetting({ active }: { active: boolean }) {
  const [status, setStatus] = useState<AutostartStatus | null>(null);
  const [pending, setPending] = useState<"read" | "save" | "">("");
  const [retry, setRetry] = useState(0);
  const [notice, setNotice] = useState({ message: "", error: false });
  const saving = useRef(false);

  useEffect(() => {
    if (!active || saving.current) return;
    const abort = new AbortController();
    setPending("read");
    setNotice({ message: "", error: false });
    request<AutostartStatus>(autostartPath, "GET", undefined, abort.signal).then((result) => {
      if (!abort.signal.aborted) setStatus(result);
    }).catch((error: unknown) => {
      if (abort.signal.aborted) return;
      setStatus(null);
      setNotice({ message: errorMessage(error), error: true });
    }).finally(() => {
      if (!abort.signal.aborted) setPending("");
    });
    return () => abort.abort();
  }, [active, retry]);

  async function change(enabled: boolean) {
    if (saving.current) return;
    saving.current = true;
    setPending("save");
    setNotice({ message: "", error: false });
    try {
      const result = await request<AutostartStatus>(autostartPath, "POST", { enabled });
      setStatus(result);
      setNotice({ message: result.enabled ? "已开启开机自启动。" : "已关闭开机自启动。", error: false });
    } catch (error) {
      setNotice({ message: errorMessage(error), error: true });
    } finally {
      saving.current = false;
      setPending("");
    }
  }

  return <section className="panel settings-paper settings-startup" aria-labelledby="startup-heading" aria-busy={Boolean(pending)}>
    <div className="panel-head"><div><h2 id="startup-heading"><Play size={19} />启动</h2><p>登录 Windows 后自动打开 Paper Whip 和 ActivityWatch。勾选后立即保存。</p></div></div>
    <label className="check"><input type="checkbox" checked={status?.enabled ?? false}
      disabled={!status?.supported || Boolean(pending)}
      onChange={(event) => void change(event.target.checked)} />开机自启动</label>
    {pending && <p className="rule-loading muted" role="status"><Spinner />{pending === "read" ? "正在读取启动设置" : "正在保存启动设置"}</p>}
    {status && !status.supported && <p className="muted">此设置适用于 Windows 桌面。</p>}
    <Feedback text={notice.message} error={notice.error} />
    {!status && !pending && notice.error && <button className="secondary align-start" type="button"
      onClick={() => setRetry((value) => value + 1)}>重新读取</button>}
  </section>;
}

export function SettingsEditor({ onSave, active, privacy, date, activityRevision, trackedFile, lastSnapshot, onShowProgress }: {
  onSave: () => void;
  active: boolean;
  date?: string;
  activityRevision?: number;
  trackedFile?: string | null;
  lastSnapshot?: string | null;
  onShowProgress: () => void;
  privacy: boolean;
}) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [edits, setEdits] = useState<SettingsPatch>({});
  const [confirmDiff, setConfirmDiff] = useState(false);
  const [continueFrom, setContinueFrom] = useState<string | null>(null);
  const [lineEdits, setLineEdits] = useState<Partial<Record<Lists, string>>>({});
  const [pending, setPending] = useState("");
  const [ruleBusy, setRuleBusy] = useState(false);
  const [notice, setNotice] = useState({ message: "", error: false });

  useEffect(() => {
    const abort = new AbortController();
    request<Settings>("/api/settings", "GET", undefined, abort.signal).then((result) => {
      if (!abort.signal.aborted) setSettings(result);
    }).catch((error: unknown) => {
      if (!abort.signal.aborted) setNotice({ message: errorMessage(error), error: true });
    });
    return () => abort.abort();
  }, [trackedFile]);

  if (!settings) return <div className="form-stack">
    <h1 className="workbench-title">设置</h1>
    {notice.error ? <Feedback text={notice.message} error /> : <div className="panel"><Spinner /> 正在读取设置</div>}
  </div>;

  function update<K extends keyof SettingsPatch>(key: K, value: SettingsPatch[K]) {
    setNotice({ message: "", error: false });
    setEdits((prior) => ({ ...prior, [key]: value }));
  }

  const fields = { ...settings, ...edits };
  const folder = fields.directory_mode;
  const selectedPath = folder ? fields.paper_dir : fields.paper_file;
  const savedPath = settings.directory_mode ? settings.paper_dir : settings.paper_file;
  const canContinue = !folder && settings.paper_file && selectedPath && settings.paper_file !== selectedPath;
  const patch = { ...edits, ...(canContinue && continueFrom ? { continue_from: continueFrom } : {}),
    ...Object.fromEntries(Object.entries(lineEdits).map(([key, value]) => [key, value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)])) };
  function setPath(path: string) {
    setContinueFrom(null);
    update(folder ? "paper_dir" : "paper_file", path || null);
  }
  const dirty = Object.values(patch).some((value) => value !== undefined);
  const enablingDiff = fields.privacy_mode === "diff" && settings.privacy_mode !== "diff";
  const needsConfirmation = enablingDiff && !confirmDiff;

  async function run(action: string, task: () => Promise<void>) {
    setPending(action);
    setNotice({ message: "", error: false });
    try { await task(); }
    catch (error) { setNotice({ message: errorMessage(error), error: true }); }
    finally { setPending(""); }
  }

  function updateSavedRules(rules: ActivityRule[]) {
    setSettings((prior) => prior ? { ...prior, activity_rules: rules } : prior);
    onSave();
  }

  function numeric(key: Numbers, label: string, min = 0, step = 1) {
    return <label key={key}>{label}<input type="number" min={min} step={step} value={fields[key] ?? ""} onChange={(event) => update(key, Number(event.target.value))} /></label>;
  }

  function list(key: Lists, label: string, rows = 3) {
    return <label key={key}>{label}<textarea aria-label={label} rows={rows} value={lineEdits[key] ?? (fields[key] ?? []).join("\n")} onChange={(event) => {
      setNotice({ message: "", error: false });
      setLineEdits((prior) => ({ ...prior, [key]: event.target.value }));
    }} /></label>;
  }

  return <div className="settings-layout">
    <div className="settings-actions">
      <h1 className="workbench-title">设置</h1>
      <div className="settings-result">
        {notice.message ? <Feedback text={notice.message} error={notice.error} />
          : <p>{needsConfirmation ? "请在隐私设置中确认发送范围。" : dirty ? "有尚未保存的修改。" : savedPath ? "设置会保存在本机。" : "选择稿件后，点「保存设置」开始跟踪。"}</p>}
      </div>
      <button type="button" className="text-button model-link" onClick={() => {
        const panel = settingsSection("model-heading");
        panel?.scrollIntoView({ block: "start" });
        panel?.querySelector("input")?.focus({ preventScroll: true });
      }}><Cloud size={15} />配置 AI</button>
      <button className="primary" type="button" disabled={!dirty || needsConfirmation || Boolean(pending) || ruleBusy} onClick={() => void run("save", async () => {
        await request("/api/settings", "PUT", enablingDiff ? { ...patch, confirm_diff: confirmDiff } : patch);
        setConfirmDiff(false);
        setContinueFrom(null);
        setSettings(await request<Settings>("/api/settings"));
        setEdits({});
        setLineEdits({});
        setNotice({ message: "设置已保存。", error: false });
        onSave();
      })}>{pending === "save" ? <Spinner /> : <Save size={17} />}保存设置</button>
    </div>
    <SettingsIndex active={active} />
    <fieldset className="settings-grid" disabled={Boolean(pending)}>
      <section className="panel settings-paper" aria-labelledby="paper-heading">
        <div className="panel-head"><div><h2 id="paper-heading"><FolderOpen size={19} />跟踪稿件</h2><p>快照会在本机保留 Word / WPS 原稿。等首次快照完成后再修改，才能统计这次新增的内容。</p></div></div>
        <div className="rule-filters align-start" role="group" aria-label="跟踪模式">
          {[false, true].map((directory) => <button type="button" key={String(directory)} aria-pressed={folder === directory} onClick={() => {
            if (folder === directory) return;
            setContinueFrom(null);
            update("directory_mode", directory);
            update("paper_file", directory ? null : settings.paper_file);
            update("paper_dir", directory ? settings.paper_dir : null);
          }}>{directory ? "论文文件夹" : "单份总稿"}</button>)}
        </div>
        <div className="document-path"><label htmlFor="word-file">{folder ? "章节文件夹路径" : "Word / WPS 文件路径"}</label>
          <div className="path-field"><input id="word-file" value={selectedPath ?? ""} placeholder={folder ? "D:/论文/各章" : "D:/论文/稿件.docx"} onChange={(event) => setPath(event.target.value)} />
          {native && <button className="secondary" type="button" onClick={() => void run("pick", async () => {
            const selected = await native?.invoke<string | null>(folder ? "pick_folder" : "pick_docx");
            if (selected) setPath(selected);
          })}><FolderOpen size={16} />{folder ? "选择文件夹" : "选择文件"}</button>}</div></div>
        {folder && <>
          <p className="hint">此文件夹及子文件夹中的 .docx 都会存入同一份历史记录并合并统计。请把无关文件、总稿和备份单独存放，防止重复计数。</p>
          {list("excluded_dirs", "排除的子文件夹名（每行一项，所有层级生效）", 3)}
        </>}
        {canContinue ? <label className="check"><input type="checkbox" checked={Boolean(continueFrom)}
          onChange={(event) => setContinueFrom(event.target.checked ? settings.paper_file : null)} />
          这是另存的新版本，续接原稿的计划、热力图和历史快照</label>
          : !folder && settings.paper_file && <p className="hint">另存了新版本？选择新文件后勾选「续接」，再保存设置。</p>}
        {selectedPath && selectedPath === savedPath &&
          <div className="snapshot-note" role="status">
            <span>{trackedFile === selectedPath && lastSnapshot
              ? `最近快照 ${lastSnapshot.slice(0, 16).replace("T", " ")}。现在可以修改稿件并保存。`
              : "正在等待首次快照。若长时间未完成，请确认 Word 能打开这份稿件，再到「进度与日报」点「立即快照」。"}</span>
            <button className="text-button" type="button" onClick={onShowProgress}>查看进度与日报</button>
          </div>}
        {list("excludes", "忽略的章节标题（每行一项）", 2)}
      </section>

      <AutostartSetting active={active} />

      <ActivityRulesPanel active={active} date={date} activityRevision={activityRevision}
        onRulesChange={updateSavedRules} onBusy={setRuleBusy}>
        <div className="fields duo">{list("research_patterns", "科研正则")}{list("slack_patterns", "分心正则")}{list("writing_apps", "写作软件正则")}{list("message_apps", "消息软件正则")}</div>
        <button type="button" className="secondary align-start"
          disabled={!advancedRuleKeys.some((key) => lineEdits[key] !== undefined)}
          onClick={() => void run("advanced", async () => {
            const changes = Object.fromEntries(advancedRuleKeys.filter((key) => patch[key] !== undefined).map((key) => [key, patch[key]]));
            setSettings(await request<Settings>("/api/settings", "PUT", changes));
            setLineEdits((prior) => {
              const next = { ...prior };
              for (const key of advancedRuleKeys) delete next[key];
              return next;
            });
            setNotice({ message: "高级匹配设置已保存。", error: false });
            onSave();
          })}>保存高级匹配设置</button>
      </ActivityRulesPanel>

      <section className="panel form-stack" aria-labelledby="model-heading">
        <div className="panel-head"><div><h2 id="model-heading"><Cloud size={19} />云端模型</h2><p>本地日报无需密钥。要启用 AI 复盘，填写兼容 OpenAI 的服务信息，测试并保存后再点「总结今日」。</p></div></div>
        <div className="fields duo">
          <label>API 地址<input type="url" value={fields.llm_base_url} onChange={(event) => update("llm_base_url", event.target.value)} placeholder="https://api.openai.com/v1" /></label>
          <label>模型名称<input value={fields.llm_model} onChange={(event) => update("llm_model", event.target.value)} /></label>
        </div>
        <label>API 密钥<input type="password" autoComplete="off" value={edits.llm_api_key ?? ""} onChange={(event) => update("llm_api_key", event.target.value || undefined)} placeholder={edits.llm_api_key === "" ? "保存后移除密钥" : settings.llm_key_configured ? "已配置，填写可更换" : "输入 API 密钥"} /></label>
        {settings.llm_key_configured && <button type="button" className="text-button align-start"
          onClick={() => update("llm_api_key", edits.llm_api_key === "" ? undefined : "")}>
          {edits.llm_api_key === "" ? "撤销移除" : "移除已保存的密钥"}</button>}
        <div className="fields duo">
          <label>提醒语气<select value={fields.persona} onChange={(event) => update("persona", event.target.value)}><option>严厉导师</option><option>毒舌督工</option><option>温和鼓励</option></select></label>
          {numeric("llm_timeout", "请求超时（秒）", 1)}
        </div>
        <button className="secondary align-start" type="button" onClick={() => void run("llm", async () => {
          await request("/api/settings/test-llm", "POST", patch);
          setNotice({ message: dirty ? "模型连接成功。点「保存设置」后生效。" : "模型连接成功。", error: false });
        })}>{pending === "llm" ? <Spinner /> : <Radio size={16} />}测试当前配置</button>
      </section>

      <section className="panel form-stack" aria-labelledby="privacy-heading">
        <div className="panel-head"><div><h2 id="privacy-heading"><Shield size={19} />隐私设置</h2><p>适用于所有稿件。使用 AI 规划时，模型会收到表单中的主题和要求。</p></div></div>
        <label>稿件分享范围<select value={fields.privacy_mode} onChange={(event) => {
          setConfirmDiff(false);
          update("privacy_mode", event.target.value as Settings["privacy_mode"]);
        }}><option value="metadata_only">仅稿件统计（默认）</option><option value="diff">允许发送论文摘录</option></select></label>
        {fields.privacy_mode === "diff" ? <>
          <p className="hint">AI 复盘可能发送章节名及新增和删除的正文。AI 规划可发送章节名、任务或要点。已配置的 Webhook 将收到可能含文件名的日报摘录。只有匹配下方规则的文字会被替换。</p>
          {enablingDiff && <label className="check"><input type="checkbox" checked={confirmDiff}
            onChange={(event) => setConfirmDiff(event.target.checked)} />同意向已配置的服务发送上述内容</label>}
          {numeric("max_diff_chars", "AI 复盘正文摘录字符上限")}
        </> : <p className="hint">AI 复盘只获取稿件统计和活动汇总，章节名用编号代替。已配置的 Webhook 仅收到进度计数。</p>}
        <label className="check"><input type="checkbox" checked={fields.share_activity_titles} onChange={(event) => update("share_activity_titles", event.target.checked)} />额外允许模型接收窗口标题，用于复盘和升级提醒</label>
        <div className="fields duo">
          {list("redact_keywords", "脱敏关键词（每行一项）", 2)}
          {list("redact_patterns", "脱敏正则（每行一项）", 2)}
        </div>
      </section>

      <section className="panel form-stack" aria-labelledby="reminder-heading">
        <div className="panel-head"><div><h2 id="reminder-heading"><Settings2 size={19} />提醒与复盘</h2><p>监督开启时按以下规则提醒。日报在本地零点归档。</p></div></div>
        <label className="check"><input type="checkbox" checked={fields.toast_enabled} onChange={(event) => update("toast_enabled", event.target.checked)} />显示 Windows 通知</label>
        <div className="fields duo">{numeric("light_minutes", "轻提醒（分）", 0.1, 0.1)}{numeric("strong_minutes", "升级提醒（分）", 0.1, 0.1)}</div>
        <div className="fields duo">{numeric("word_reminder_minutes", "未保存提醒（分）", 0.1, 0.1)}{numeric("cooldown_minutes", "提醒冷却（分）", 0, 0.1)}</div>
        <div className="fields duo">{numeric("message_grace_minutes", "消息软件宽限（分）", 0, 0.1)}{numeric("backfill_days", "补报天数", 1)}</div>
        <label>时区<input value={fields.timezone} onChange={(event) => update("timezone", event.target.value)} /></label>
      </section>

      <PhraseSettings />
      <section className="panel form-stack" aria-labelledby="delivery-heading">
        <div className="panel-head"><div><h2 id="delivery-heading"><Radio size={19} />采集与推送</h2><p>启动桌面端时会尝试运行 ActivityWatch，可能记录窗口标题。关闭监督不会停止采集。从托盘退出时会关闭本次启动的内置实例。</p></div></div>
        <div className="fields duo">
          <label>ActivityWatch 本机地址<input type="url" value={fields.aw_url} onChange={(event) => update("aw_url", event.target.value)} /></label>
          <label>ActivityWatch 设备名<span className="optional">选填</span><input value={fields.aw_hostname ?? ""} onChange={(event) => update("aw_hostname", event.target.value || null)} /></label>
        </div>
        <div className="fields duo">{numeric("debounce_seconds", "保存防抖（秒）", 0.1, 0.1)}{numeric("poll_seconds", "活动轮询（秒）", 0.1, 0.1)}</div>
        <label>推送方式<select value={fields.webhook_kind ?? ""} onChange={(event) => update("webhook_kind", event.target.value || null)}><option value="">关闭</option><option value="feishu">飞书</option><option value="wecom">企业微信</option><option value="dingtalk">钉钉</option><option value="serverchan">Server 酱</option></select></label>
        {fields.webhook_kind && <><label>Webhook 地址<input type="password" autoComplete="off" value={edits.webhook_url ?? ""} onChange={(event) => update("webhook_url", event.target.value || undefined)} placeholder={settings.webhook_configured ? "已配置，填写可更换" : "输入 Webhook 地址"} /></label>
          <button className="secondary align-start" type="button" onClick={() => void run("webhook", async () => {
            await request("/api/settings/test-webhook", "POST", patch);
            setNotice({ message: "测试通知已发送。", error: false });
          })}>{pending === "webhook" ? <Spinner /> : <Radio size={16} />}发送测试通知</button></>}
      </section>

      {!privacy && <Updates />}
    </fieldset>
  </div>;
}
