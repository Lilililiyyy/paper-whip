import os
import tempfile
from dataclasses import dataclass, replace
from datetime import datetime, time
from io import StringIO
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import yaml
from dotenv import dotenv_values, set_key

from .activity import Activity
from .activity_categories import (
    ACADEMIC_PRESETS, DEFAULT_CATEGORIES, ActivityCategory, academic_categories, category_id, parse_categories,
)
from .activity_rules import ActivityRule, app_key
from .config import Settings, document_workspace
from .docx_tracker import Tracker
from .llm import LanguageModel
from .notifier import push_report
from .onboarding import SAMPLE, OnboardingRequest, initial_plan, manuscript_source, unchanged_demo
from .planner import PaperPlan, PlanStore
from .report import Reports
from .runtime import Runtime


SETTINGS_KEYS = {
    "paper_dir", "directory_mode", "excluded_dirs",
    "paper_file", "timezone", "target_words", "target_images", "target_tables", "deadline", "aw_url", "aw_hostname", "excludes",
    "activity_rules", "writing_apps", "message_apps", "research_patterns", "slack_patterns", "message_grace_minutes",
    "backfill_days", "light_minutes", "strong_minutes",
    "word_reminder_minutes", "cooldown_minutes", "persona", "privacy_mode",
    "share_activity_titles", "redact_keywords", "redact_patterns", "max_diff_chars", "llm_timeout",
    "llm_base_url", "llm_model", "llm_api_key", "webhook_kind", "webhook_url", "toast_enabled",
    "debounce_seconds", "poll_seconds",
}
ENV_KEYS = {"llm_api_key", "llm_base_url", "llm_model", "webhook_url"}
ACTIVITY_RULE_KEYS = {"activity_rules", "research_patterns", "slack_patterns", "writing_apps", "message_apps"}
ACTIVITY_KEYS = ACTIVITY_RULE_KEYS | {"activity_categories"}


def _model_origin(address: str) -> tuple[str, str | None, int]:
    url = urlsplit(address)
    try:
        port = url.port
    except ValueError:
        raise ValueError("请检查 API 地址中的端口号。") from None
    default_port = 443 if url.scheme == "https" else 80
    return url.scheme, url.hostname, default_port if port is None else port


def paper_key(settings: Settings) -> str:
    return settings.document_data_dir.name if settings.tracked_path else "no-document"


def document_settings(settings: Settings, plan: PaperPlan | None) -> Settings:
    changes = {}
    if settings.tracked_path or settings.single_document_only:
        changes["reports_dir"] = settings.reports_dir / paper_key(settings)
    if plan is not None:
        changes.update(target_words=plan.target_words, target_images=plan.target_images,
                       target_tables=plan.target_tables, deadline=plan.deadline,
                       section_targets={chapter.title: chapter.target_words for chapter in plan.chapters})
    return settings.model_copy(update=changes)


@dataclass
class Services:
    config: Settings
    tracker: Tracker
    activity: Activity
    reports: Reports
    model: LanguageModel
    runtime: Runtime
    plan: PaperPlan | None


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class Workspace:
    def __init__(self, config_path: Path, config: Settings):
        self.path = config_path
        self.base = config.model_copy(update={"single_document_only": not config.directory_mode})
        self.plans = PlanStore(config.data_dir)
        self.lock = RLock()
        self.revision = 0
        self.running = False
        self.focus_cache = (None, {})
        self._rule_undo: tuple[str, list[ActivityRule]] | None = None
        self._onboarding_demo: Path | None = None
        self.services = self._build(self.base)

    def _build(self, base: Settings) -> Services:
        plan = self.plans.read(paper_key(base)) if base.tracked_path else None
        config = document_settings(base, plan)
        tracker = Tracker(config)
        activity = Activity(config)
        model = LanguageModel(config)
        reports = Reports(config, tracker, activity, model)
        return Services(config, tracker, activity, reports, model, Runtime(config, tracker, activity, reports, model), plan)

    def start(self) -> None:
        with self.lock:
            self.services.runtime.start()
            self.running = True

    def stop(self) -> None:
        with self.lock:
            self.running = False
            self.services.runtime.stop()

    def active(self) -> Services:
        with self.lock:
            return self.services

    def public_settings(self) -> dict:
        with self.lock:
            value = self.base.model_dump(mode="json", include=SETTINGS_KEYS)
            if not self.base.directory_mode:
                value["paper_dir"] = None
            value.update(llm_key_configured=bool(self.base.llm_api_key and self.base.llm_api_key.get_secret_value()),
                         webhook_configured=bool(self.base.webhook_url and self.base.webhook_url.get_secret_value()))
            return value

    def candidate(self, patch: dict) -> Settings:
        patch = patch.copy()
        continue_from = patch.pop("continue_from", None)
        if set(patch) - (SETTINGS_KEYS | {"activity_categories"}):
            raise ValueError("提交中包含无法在界面修改的配置项")
        with self.lock:
            current = self.base
        values = current.model_dump()
        values.update(llm_api_key=current.llm_api_key, webhook_url=current.webhook_url)
        values.update(patch)
        # Do not implicitly start tracking siblings in a previously selected file's parent.
        if values["directory_mode"]:
            if "paper_dir" in patch or not current.directory_mode:
                folder = patch.get("paper_dir")
                if not isinstance(folder, str) or not folder.strip():
                    raise ValueError("请选择存放论文章节的文件夹")
                try:
                    selected = Path(folder.strip().strip('"')).expanduser()
                    if not selected.is_absolute():
                        raise ValueError("请填写论文文件夹的完整路径")
                    selected = selected.resolve(strict=True)
                    if selected.parent == selected:
                        raise ValueError("请选择具体的论文文件夹，避免跟踪整个磁盘")
                    with os.scandir(selected):
                        values["paper_dir"] = selected
                except OSError:
                    raise ValueError("所选论文文件夹不存在或没有读取权限") from None
            values["paper_file"] = patch.get("paper_file")
        else:
            if patch.get("paper_dir"):
                raise ValueError("请先选择论文文件夹模式")
            values["paper_dir"] = current.paper_dir
            values["single_document_only"] = True
        if values.get("llm_api_key") == "":
            values["llm_api_key"] = None
        if values.get("webhook_url") == "":
            values["webhook_url"] = None
        if values.get("paper_file"):
            if not isinstance(values["paper_file"], (str, Path)):
                raise ValueError("请选择有效的稿件路径")
            value = values["paper_file"]
            path = Path(value.strip().strip('"') if isinstance(value, str) else value).expanduser()
            values["paper_file"] = self.path.parent / path
        config = Settings.model_validate(values)
        if "llm_base_url" in patch:
            origin = _model_origin(config.llm_base_url)
            if "llm_api_key" not in patch and current.llm_api_key and origin != _model_origin(current.llm_base_url):
                raise ValueError("模型服务地址已更换。请为新地址重新填写 API 密钥，旧密钥不会自动发送。")
        if patch.keys() & {"activity_rules", "activity_categories"}:
            assignable = {group.id for group in config.activity_categories if group.id != "writing"}
            if any(category_id(rule.category) not in assignable for rule in config.activity_rules):
                raise ValueError("活动规则只能归入现有的可选分类")
        if config.paper_file != current.paper_file and config.paper_file and not config.paper_file.is_file():
            raise ValueError("所选 Word 文档不存在")
        if continue_from is not None:
            if current.paper_file is None or continue_from != str(current.paper_file):
                raise PlanDocumentChanged("原稿已切换，请刷新后再续接。")
            if config.paper_file is None or config.paper_file == current.paper_file:
                raise ValueError("请选择另存后的新稿件")
            key = paper_key(current)
            if paper_key(config) != key:
                target = document_workspace(config.data_dir, config.paper_file)
                if target.name in current.document_links or target.exists() or self.plans.read(target.name):
                    raise ValueError("新稿已有独立记录。请取消续接，直接切换到这份稿件。")
                try:
                    with ZipFile(config.paper_file) as package:
                        package.getinfo("word/document.xml")
                except (OSError, KeyError, BadZipFile):
                    raise ValueError("新稿暂时无法读取，请等 Word 或 WPS 保存完成后重试。") from None
                config.document_links[target.name] = key
        return config

    def _env_update(self, changes: dict, previous: bytes | None) -> bytes:
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as handle:
            path = Path(handle.name)
        try:
            if previous is not None:
                path.write_bytes(previous)
            for key, value in changes.items():
                if value:
                    set_key(path, key.upper(), value, encoding="utf-8")
                else:
                    # dotenv warns on absent entries. Empty values are treated as unset by Settings.
                    set_key(path, key.upper(), "", encoding="utf-8")
            return path.read_bytes()
        finally:
            path.unlink(missing_ok=True)

    def onboarding_options(self) -> dict:
        with self.lock:
            custom = bool(self.base.activity_rules) or self.base.activity_categories not in (
                DEFAULT_CATEGORIES, academic_categories("general"),
            )
            return {
                "revision": self.revision, "demo_available": SAMPLE.is_file(),
                "persona": self.base.persona if self.path.exists() else "温和鼓励",
                "presets": [] if custom else [
                    {"id": key, "name": name, "examples": examples}
                    for key, (name, examples) in ACADEMIC_PRESETS.items()
                ],
            }

    def finish_onboarding(self, payload: OnboardingRequest) -> dict:
        with self.lock:
            if self.base.tracked_path or self.revision != payload.revision:
                raise PlanDocumentChanged("稿件或设置已经改变。请重新打开引导。")
            if payload.deadline < datetime.now(self.base.tz).date():
                raise ValueError("请选择今天或将来的截止日。")
            categories = academic_categories(payload.preset) if self.onboarding_options()["presets"] else None
            try:
                with manuscript_source(payload) as path:
                    patch = {"paper_file": path, "persona": payload.persona}
                    candidate = self.candidate(patch)
                    plan, warnings = None, []
                    if self.plans.read(paper_key(candidate)) is None:
                        plan, warnings = initial_plan(candidate.paper_file, payload)
                    else:
                        warnings.append("这份稿件已有计划，已保留原来的章节和目标。")
                    self.save_settings(patch, _onboarding_categories=categories, _onboarding_plan=plan)
            except OSError:
                raise ValueError("未能读写引导文件。请检查文档是否已保存到本机、目录是否可写。") from None
            self._onboarding_demo = self.base.paper_file if payload.demo else None
            return {"paper_file": str(self.base.paper_file), "document_id": paper_key(self.base),
                    "demo": payload.demo, "warnings": warnings}

    def open_onboarding_demo(self) -> dict:
        with self.lock:
            path = self._onboarding_demo
            if not path or self.base.paper_file != path or not unchanged_demo(path):
                raise ValueError("示例稿已更改或切换。请通过 Word / WPS 打开正在跟踪的文档。")
            try:
                os.startfile(path)
            except (AttributeError, OSError):
                raise ValueError("请在 Word 或 WPS 中手动打开下方路径的示例副本。") from None
            return {"ok": True}

    def save_settings(self, patch: dict, *, _onboarding_categories: tuple[ActivityCategory, ...] | None = None,
                      _onboarding_plan: PaperPlan | None = None) -> dict:
        with self.lock:
            # Acknowledge this change only. Never persist or return the confirmation.
            patch = patch.copy()
            confirmed = patch.pop("confirm_diff", False)
            if "activity_categories" in patch:
                raise ValueError("请在活动分类管理中修改分类")
            if _onboarding_categories is not None:
                patch["activity_categories"] = _onboarding_categories
            if patch and patch.keys() <= ACTIVITY_RULE_KEYS:
                self._commit_activity_rules(self.candidate(patch))
                return self.public_settings()
            for key in ENV_KEYS & patch.keys():
                inherited = os.getenv(key.upper())
                if inherited and patch[key] != inherited:
                    raise ValueError(f"{key.upper()} 由进程环境变量管理，请修改后重启 Paper Whip")
            candidate = self.candidate(patch)
            if self.base.privacy_mode != "diff" and candidate.privacy_mode == "diff" and confirmed is not True:
                raise ValueError("请在隐私设置中确认允许向已配置的服务发送论文摘录")
            next_services = self._build(candidate)
            if _onboarding_plan is not None:
                if next_services.plan is not None:
                    raise PlanDocumentChanged("这份稿件已有计划。请重新打开引导。")
                # Finish the baseline before exposing the demo or inviting the first edit.
                next_services.tracker.scan()
                if not next_services.tracker.last_document_snapshot():
                    raise ValueError("暂未读到稿件。请确认是未加密的本地 .docx，保存完成后重试。")
                config = document_settings(candidate, _onboarding_plan)
                next_services.config = next_services.runtime.config = next_services.reports.config = config
                next_services.plan = _onboarding_plan
            env_path = self.path.with_name(".env")
            old_config = self.path.read_bytes() if self.path.exists() else None
            old_env = env_path.read_bytes() if env_path.exists() else None
            previous_yaml = yaml.safe_load(old_config) or {} if old_config else {}
            if not isinstance(previous_yaml, dict):
                previous_yaml = {}
            previous_env = dotenv_values(stream=StringIO(old_env.decode("utf-8-sig"))) if old_env else {}
            env_changes = {key: previous_yaml[key] for key in ENV_KEYS
                           if isinstance(previous_yaml.get(key), str) and previous_yaml[key] and not previous_env.get(key.upper())}
            env_changes.update({key: patch[key] or "" for key in ENV_KEYS if key in patch})
            config_bytes = yaml.safe_dump(candidate.model_dump(mode="json", exclude=ENV_KEYS),
                                          sort_keys=False, allow_unicode=True).encode("utf-8")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            env_bytes = self._env_update(env_changes, old_env) if env_changes else None
            was_running = self.running
            if was_running:
                self.services.runtime.stop()
            try:
                _write(self.path, config_bytes)
                if env_bytes is not None:
                    _write(env_path, env_bytes)
                if was_running:
                    next_services.runtime.start()
                if _onboarding_plan is not None:
                    try:
                        self.plans.save(paper_key(candidate), _onboarding_plan)
                    except Exception:
                        if was_running:
                            next_services.runtime.stop()
                        raise
            except Exception:
                for path, old in ((self.path, old_config), (env_path, old_env)):
                    if path == env_path and env_bytes is None:
                        continue
                    if old is None:
                        path.unlink(missing_ok=True)
                    else:
                        _write(path, old)
                if was_running:
                    self.services = self._build(self.base)
                    self.services.runtime.start()
                raise
            if self.base.activity_rules != candidate.activity_rules:
                self._rule_undo = None
            self.base = candidate
            self.services = next_services
            self.revision += 1
            return self.public_settings()

    def _activity_rule_candidate(self, rule: ActivityRule | None, previous: ActivityRule | None) -> Settings:
        rules = list(self.base.activity_rules)
        indices = {current.identity: index for index, current in enumerate(rules)}
        target = indices.get(rule.identity) if rule is not None else None
        if previous is not None:
            index = indices.get(previous.identity)
            if index is None or rules[index] != previous:
                raise ActivityRuleConflict("这条规则已被修改，请刷新后重试。")
            if target is not None and target != index:
                raise ActivityRuleConflict("这个范围已经有一条规则，请直接修改那条规则。")
            if rule is None:
                rules.pop(index)
            else:
                rules[index] = rule
        elif rule is None:
            raise ValueError("请选择要删除的规则。")
        elif target is None:
            rules.append(rule)
        else:
            rules[target] = rule
        return self.candidate({"activity_rules": rules})

    def _commit_activity_rules(self, candidate: Settings) -> bool:
        changes = {
            key: value for key, value in candidate.model_dump(mode="json", include=ACTIVITY_KEYS).items()
            if getattr(candidate, key) != getattr(self.base, key)
        }
        if not changes:
            return False
        services = self.services
        config = document_settings(candidate, services.plan)
        activity = Activity(config, transport=services.activity.transport)
        try:
            saved = yaml.safe_load(self.path.read_bytes())
        except FileNotFoundError:
            saved = candidate.model_dump(mode="json", exclude=ENV_KEYS)
        except yaml.YAMLError as error:
            raise ValueError("配置文件无法读取，请检查格式后重试。") from error
        except OSError as error:
            raise RuntimeError("无法读取配置文件，请检查文件权限后重试。") from error
        if not isinstance(saved, dict):
            raise ValueError("配置文件格式有误，请检查后重试。")
        saved.update(changes)
        try:
            _write(self.path, yaml.safe_dump(saved, sort_keys=False, allow_unicode=True).encode("utf-8"))
        except OSError as error:
            raise RuntimeError("活动规则未保存，请检查配置文件能否写入后重试。") from error

        services.runtime.replace_activity(activity)
        services.reports.activity = activity
        services.reports.config = config
        self.services = replace(services, config=config, activity=activity)
        self.base = candidate
        self.focus_cache = (None, {})
        if changes.keys() & {"activity_rules", "activity_categories"}:
            self._rule_undo = None
        self.revision += 1
        return True

    def _public_activity_rules(self) -> list[dict]:
        return [rule.model_dump(mode="json") for rule in self.base.activity_rules]

    def public_activity_categories(self) -> dict:
        with self.lock:
            return {"categories": [group.as_dict() for group in self.base.activity_categories],
                    "rules": self._public_activity_rules(), "revision": self.revision}

    def save_activity_categories(self, groups: list[ActivityCategory], revision: int,
                                 reassign: dict[str, str], assign_app: str | None = None) -> dict:
        with self.lock:
            if revision != self.revision:
                raise ActivityRuleConflict("活动分类已更新，请刷新后重试")
            categories = parse_categories(groups)
            before = self.base.activity_categories
            removed = {group.id for group in before} - {group.id for group in categories}
            assignable = {group.id for group in categories if group.id != "writing"}
            if reassign.keys() - removed or set(reassign.values()) - assignable:
                raise ValueError("请选择现有分类来接收被删除分类下的规则")

            previous_apps = {app_key(app): group.id for group in before for app in group.apps}
            next_apps = {app_key(app): group.id for group in categories for app in group.apps}
            selected_app = app_key(assign_app) if assign_app is not None else None
            if selected_app is not None and selected_app not in next_apps:
                raise ValueError("请选择要归入分类的软件")
            rules = []
            for rule in self.base.activity_rules:
                category = category_id(rule.category)
                assigned = next_apps.get(rule.key) if rule.kind == "app" else None
                if assigned in assignable and (rule.key == selected_app or assigned != previous_apps.get(rule.key)):
                    target = assigned
                else:
                    target = reassign.get(category, category)
                if target not in assignable:
                    raise ValueError("该分类仍有已保存的规则，请先为这些规则选择新分类")
                rules.append(rule if target == category else rule.model_copy(update={"category": target}))

            candidate = self.candidate({"activity_categories": categories, "activity_rules": rules})
            self._commit_activity_rules(candidate)
            return self.public_activity_categories()

    def save_activity_rule(self, rule: ActivityRule) -> dict:
        with self.lock:
            self._commit_activity_rules(self._activity_rule_candidate(rule, None))
            return self.public_settings()

    def change_activity_rule(self, rule: ActivityRule | None, previous: ActivityRule | None) -> dict:
        with self.lock:
            before = self.base.activity_rules
            token = None
            if self._commit_activity_rules(self._activity_rule_candidate(rule, previous)):
                token = uuid4().hex
                self._rule_undo = (token, before)
            return {"rules": self._public_activity_rules(), "undo_token": token}

    def undo_activity_rule(self, token: str) -> dict:
        with self.lock:
            change = self._rule_undo
            if change is None or change[0] != token:
                raise ActivityRuleConflict("规则已有更新，这次修改无法撤销。")
            self._commit_activity_rules(self.candidate({"activity_rules": change[1]}))
            return {"rules": self._public_activity_rules()}

    def preview_activity_rule(self, rule: ActivityRule | None, previous: ActivityRule | None) -> dict:
        with self.lock:
            services = self.services
            candidate = self._activity_rule_candidate(rule, previous)
        return services.activity.preview(datetime.now(services.config.tz), candidate.activity_rules, rule)

    def save_plan(self, plan: PaperPlan, document_id: str | None) -> PaperPlan:
        with self.lock:
            if self.base.tracked_path is None:
                raise ValueError("先选择要追踪的 Word 文档")
            key = paper_key(self.base)
            if document_id != key:
                raise PlanDocumentChanged("计划所属的 Word 文档已切换。刷新写作台后重试。")
            self.plans.save(key, plan)
            config = document_settings(self.base, plan)
            self.services.config = self.services.reports.config = self.services.runtime.config = config
            self.services.plan = plan
            self.revision += 1
        return plan

    def focus(self, services: Services, now: datetime, status: dict) -> dict:
        key = (id(services), now.date(), status.get("last_poll"), status.get("supervision_revision"))
        with self.lock:
            if self.focus_cache[0] == key:
                return self.focus_cache[1]
        start = datetime.combine(now.date(), time.min, now.tzinfo)
        intervals = services.runtime.supervision.intervals(start, now)
        totals = services.activity.get(start, now, intervals=intervals)["seconds"] if intervals else {}
        with self.lock:
            self.focus_cache = (key, totals)
        return totals

    def test_model(self, patch: dict):
        model = LanguageModel(self.candidate(patch))
        if not model.enabled:
            raise ValueError("填写 API 密钥和模型后再测试")
        model.test_connection()

    def test_webhook(self, patch: dict):
        settings = self.candidate(patch)
        push_report(settings, datetime.now(settings.tz).date(), "Paper Whip 连接测试。")

    def open_reports(self):
        if hasattr(os, "startfile"):
            os.startfile(self.active().reports.directory)


class PlanDocumentChanged(ValueError):
    pass


class ActivityRuleConflict(ValueError):
    pass
