"""Plain-text rules shared by saved settings and the activity classifier."""

import re
from pathlib import PureWindowsPath
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator


RESEARCH_PATTERNS = (
    r"\b(?:zotero|endnote|cajviewer|matlab|originlab|origin\d*|pycharm\w*|code|acrord32|acrobat|sumatrapdf)(?:\.exe)?\b",
    r"知网|万方数据|谷歌学术|百度学术|web of science|science\s?direct|google scholar|pubmed",
    r"\b(?:cnki\.net|wanfangdata\.com\.cn|arxiv\.org|nature\.com|ieee\.org|springer\.com|github\.com|overleaf\.com|chatgpt\.com|claude\.ai|deepseek\.com)\b",
)
SLACK_PATTERNS = (
    r"\b(?:bilibili|zhihu|weibo|douyin|taobao|jd|hupu|iqiyi|steampowered|twitch|netflix)\.(?:com|tv)\b",
    r"哔哩哔哩|知乎|微博|抖音|淘宝|京东|虎扑|百度贴吧|爱奇艺|斗鱼",
    r"\b(?:steamwebhelper|gamebar|leagueclient)(?:\.exe)?\b",
)
ACTIVITY_ID_PATTERN = r"^[a-z][a-z0-9_-]{0,39}$"
LEGACY_CATEGORY_IDS = {"research": "office", "routine": "office"}


def app_key(value: str) -> str:
    return PureWindowsPath(value).name.strip().casefold().removesuffix(".exe")


def domain_key(value: str) -> str:
    try:
        parsed = urlsplit(value if "://" in value else "//" + value)
        if parsed.scheme not in {"", "http", "https"} or parsed.username is not None:
            return ""
        host = (parsed.hostname or "").rstrip(".").removeprefix("www.")
        host = host.encode("idna").decode("ascii").casefold()
    except (UnicodeError, ValueError):
        return ""
    if host and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in host.split(".")):
        return host if "." in host or host == "localhost" else ""
    return ""


class ActivityRuleScope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["app", "domain"]
    value: str = Field(min_length=1, max_length=400)

    @property
    def key(self) -> str:
        return app_key(self.value) if self.kind == "app" else domain_key(self.value)

    @model_validator(mode="after")
    def normalize(self):
        if not self.key:
            raise ValueError("请选择有效的软件或网站")
        if self.kind == "domain":
            self.value = self.key
        return self


class ActivityRule(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["app", "domain", "title"]
    value: str = Field(min_length=1, max_length=400)
    category: str = Field(pattern=ACTIVITY_ID_PATTERN)
    scope: ActivityRuleScope | None = None

    @property
    def key(self) -> str:
        if self.kind == "app":
            return app_key(self.value)
        if self.kind == "domain":
            return domain_key(self.value)
        return self.value.casefold()

    @property
    def identity(self) -> tuple[str, str, str | None, str | None]:
        scope = self.scope
        return (self.kind, self.key, scope.kind, scope.key) if scope else (self.kind, self.key, None, None)

    @model_serializer(mode="wrap")
    def serialize(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        if self.scope is None:
            data.pop("scope", None)
        return data

    @model_validator(mode="after")
    def normalize(self):
        if self.category in {"writing", "afk", "unknown"}:
            raise ValueError("请选择可手动归类的活动分类")
        if self.scope and self.kind != "title":
            raise ValueError("只有窗口标题规则可以再限定软件或网站")
        key = self.key
        if not key:
            label = "网站域名或网址" if self.kind == "domain" else "软件名称"
            raise ValueError(f"请填写有效的{label}")
        if self.kind == "domain":
            # Store the host only, never the address path, query, or fragment.
            self.value = key
        return self
