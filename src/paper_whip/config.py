import ipaddress
import os
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from .activity_categories import ActivityCategory, DEFAULT_CATEGORIES, parse_categories
from .activity_rules import ActivityRule, LEGACY_CATEGORY_IDS, RESEARCH_PATTERNS, SLACK_PATTERNS


def document_workspace(data_dir: Path, paper_file: Path | None) -> Path:
    if paper_file is None:
        return data_dir
    canonical = os.path.normcase(str(paper_file.resolve()))
    key = sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return data_dir / "documents" / key


def is_manuscript(path: Path) -> bool:
    return (path.suffix.casefold() == ".docx" and not path.name.startswith(("~", "."))
            and not path.stem.casefold().endswith((".tmp", ".temp", ".bak")))


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_dir: Path | None = None
    paper_file: Path | None = None
    single_document_only: bool = False
    directory_mode: bool = Field(default=False, strict=True)
    excluded_dirs: list[str] = Field(default_factory=lambda: ["备份", "历史版本", "backup", "backups"], max_length=100)
    # Save As links contain path hashes only. Never let a web client designate a workspace ID.
    document_links: dict[str, str] = Field(default_factory=dict)
    data_dir: Path = Path(".paper-whip")
    reports_dir: Path = Path("reports")
    timezone: str = "Asia/Shanghai"
    target_words: int | None = Field(default=None, gt=0)
    target_images: int = Field(default=0, ge=0, le=10_000)
    target_tables: int = Field(default=0, ge=0, le=10_000)
    deadline: date | None = None
    section_targets: dict[str, int] = Field(default_factory=dict)
    excludes: list[str] = Field(default_factory=lambda: ["目录", "参考文献", "References", "Bibliography", "致谢", "Acknowledgments", "Acknowledgements"])
    asset_extensions: list[str] = Field(default_factory=lambda: [".png", ".jpg", ".jpeg", ".svg", ".pdf", ".tif", ".tiff", ".eps", ".xlsx", ".csv", ".opju"])
    debounce_seconds: float = Field(default=4, ge=0.1)
    aw_url: str = "http://127.0.0.1:5600"
    aw_hostname: str | None = None
    poll_seconds: float = Field(default=30, ge=0.1, le=300)
    web_port: int = Field(default=8765, ge=1024, le=65535)
    activity_rules: list[ActivityRule] = Field(default_factory=list, max_length=200)
    activity_categories: tuple[ActivityCategory, ...] = DEFAULT_CATEGORIES
    writing_apps: list[str] = Field(default_factory=lambda: [r"\bwinword(?:\.exe)?\b", r"\bwps(?:\.exe)?\b"])
    message_apps: list[str] = Field(default_factory=lambda: [r"\b(?:wechat|weixin|qq|tim)(?:\.exe)?\b", "微信|腾讯QQ"])
    research_patterns: list[str] = Field(default_factory=lambda: list(RESEARCH_PATTERNS))
    slack_patterns: list[str] = Field(default_factory=lambda: list(SLACK_PATTERNS))
    message_grace_minutes: float = Field(default=5, ge=0, le=1440)
    backfill_days: int = Field(default=7, ge=1, le=90)
    light_minutes: float = Field(default=5, gt=0)
    strong_minutes: float = Field(default=15, gt=0)
    word_reminder_minutes: float = Field(default=45, gt=0)
    cooldown_minutes: float = Field(default=15, ge=0)
    toast_enabled: bool = True
    persona: Literal["严厉导师", "毒舌督工", "温和鼓励"] = "严厉导师"
    privacy_mode: Literal["diff", "metadata_only"] = "metadata_only"
    share_activity_titles: bool = False
    redact_keywords: list[str] = Field(default_factory=list)
    redact_patterns: list[str] = Field(default_factory=list)
    max_diff_chars: int = Field(default=6000, ge=0, le=30000)
    llm_timeout: float = Field(default=25, gt=0, le=120)
    llm_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    webhook_kind: Literal["feishu", "wecom", "dingtalk", "serverchan"] | None = None
    webhook_url: SecretStr | None = Field(default=None, repr=False, exclude=True)

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def tracked_path(self) -> Path | None:
        return self.paper_dir if self.directory_mode else self.paper_file

    @property
    def document_data_dir(self) -> Path:
        folder = document_workspace(self.data_dir, self.tracked_path)
        if self.paper_file and folder.name in self.document_links:
            return folder.with_name(self.document_links[folder.name])
        return folder

    @field_validator("document_links")
    @classmethod
    def validate_links(cls, links: dict[str, str]) -> dict[str, str]:
        if any(not re.fullmatch("[a-f0-9]{24}", key) for pair in links.items() for key in pair):
            raise ValueError("稿件关联记录无效")
        return links

    @field_validator("excluded_dirs")
    @classmethod
    def validate_excluded_dirs(cls, names: list[str]) -> list[str]:
        names = [name.strip() for name in names]
        if any(name in {"", ".", ".."} or len(name) > 255 or re.search(r'[/\\:*?"<>|]', name) for name in names):
            raise ValueError("排除项请只填写子文件夹名，每行一个")
        return list(dict.fromkeys(names))

    @model_validator(mode="before")
    @classmethod
    def migrate_supervision_schedule(cls, values):
        if not isinstance(values, dict):
            return values
        legacy_keys = {"work_start", "work_end", "report_time", "allow_minutes"}
        return {key: value for key, value in values.items() if key not in legacy_keys}

    @model_validator(mode="after")
    def validate_document(self):
        if self.directory_mode:
            if not self.paper_dir or self.paper_file:
                raise ValueError("文件夹模式需要选择一个论文文件夹，不能同时选择单份稿件")
            self.paper_dir = self.paper_dir.expanduser().resolve()
            self.single_document_only = False
        if self.paper_file is not None:
            selected = self.paper_file.expanduser()
            resolved = selected.resolve()
            if not all(is_manuscript(path) for path in (selected, resolved)):
                raise ValueError("请选择 Word 正式稿件（.docx）")
            if resolved.exists() and not resolved.is_file():
                raise ValueError("论文路径必须指向文件")
            self.paper_file = resolved
            self.paper_dir = resolved.parent
            self.single_document_only = True
        if self.paper_dir is None:
            raise ValueError("请设置论文文件路径或原有的论文目录")
        if self.paper_dir.resolve().is_relative_to(self.data_dir.resolve()):
            raise ValueError("数据目录必须与论文目录不同，且不能是论文目录的父级")
        return self

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("使用 IANA 时区，例如 Asia/Shanghai") from error
        return value

    @field_validator("aw_url")
    @classmethod
    def local_url(cls, value: str) -> str:
        url = urlsplit(value)
        host = (url.hostname or "").lower()
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if url.scheme not in {"http", "https"} or not loopback or url.username or url.password or url.query or url.fragment or url.path.rstrip("/"):
            raise ValueError("ActivityWatch 地址必须是回环地址，例如 http://127.0.0.1:5600")
        return value.rstrip("/")

    @field_validator("llm_base_url")
    @classmethod
    def api_url(cls, value: str) -> str:
        url = urlsplit(value)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("填写 OpenAI 兼容 API 的基础地址")
        if url.scheme == "http" and url.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("云端 API 必须使用 HTTPS")
        return value.rstrip("/")

    @field_validator("research_patterns", "slack_patterns", "writing_apps", "message_apps", "redact_patterns")
    @classmethod
    def valid_regexes(cls, values: list[str]) -> list[str]:
        for pattern in values:
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as error:
                raise ValueError(f"无效正则表达式 {pattern!r}") from error
        return values

    @field_validator("activity_rules")
    @classmethod
    def distinct_activity_rules(cls, rules: list[ActivityRule]) -> list[ActivityRule]:
        keys = {rule.identity for rule in rules}
        if len(keys) != len(rules):
            raise ValueError("同一个匹配范围和关键词只能保存一条规则")
        return rules

    @field_validator("activity_categories")
    @classmethod
    def valid_activity_categories(cls, categories: tuple[ActivityCategory, ...]) -> tuple[ActivityCategory, ...]:
        return parse_categories(categories)

    @model_validator(mode="after")
    def activity_rules_have_categories(self):
        identifiers = {category.id for category in self.activity_categories}
        if any(rule.category not in identifiers and rule.category not in LEGACY_CATEGORY_IDS for rule in self.activity_rules):
            raise ValueError("活动规则引用了不存在的分类")
        return self

    @field_validator("section_targets")
    @classmethod
    def valid_section_targets(cls, targets: dict[str, int]) -> dict[str, int]:
        if any(not title.strip() or words <= 0 for title, words in targets.items()):
            raise ValueError("章节名称必须非空，目标字数必须大于 0")
        return targets

    @model_validator(mode="after")
    def validate_reminders(self):
        if self.strong_minutes <= self.light_minutes:
            raise ValueError("升级提醒的阈值必须晚于轻提醒")
        return self


def load_settings(path: Path, *, allow_missing: bool = False) -> Settings:
    path = path.expanduser().resolve()
    if allow_missing and not path.exists():
        from .activity_categories import academic_categories

        raw = {"paper_dir": str(path.parent), "single_document_only": True,
               "activity_categories": academic_categories("general")}
    else:
        with path.open(encoding="utf-8-sig") as stream:
            raw = yaml.safe_load(stream)
    if not isinstance(raw, dict):
        raise ValueError("配置文件必须包含 YAML 键值设置")
    for name, default in (("paper_dir", None), ("paper_file", None), ("data_dir", ".paper-whip"), ("reports_dir", "reports")):
        value = raw.get(name, default)
        if isinstance(value, str):
            raw[name] = (path.parent / Path(value).expanduser()).resolve()
    env = {**dotenv_values(path.parent / ".env"), **os.environ}
    for key in ("llm_api_key", "llm_base_url", "llm_model", "webhook_url"):
        if value := env.get(key.upper()):
            raw[key] = value
    return Settings.model_validate(raw)
