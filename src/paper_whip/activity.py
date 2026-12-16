"""Classify local ActivityWatch evidence and preview the current Windows window."""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
from itertools import groupby
import os
from pathlib import PureWindowsPath
import re
from socket import gethostname
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from .activity_categories import BROWSER_APPS, MESSAGE_APPS, SYSTEM_CATEGORIES, category_id
from .activity_rules import ActivityRule, RESEARCH_PATTERNS, SLACK_PATTERNS, app_key as _app_name, domain_key
from .docx_tracker import Tracker


WATCHERS = {"currentwindow": "window", "afkstatus": "afk", "web.tab.current": "web"}
BROWSER_FAMILY = {app: family for family, apps in BROWSER_APPS.items() for app in apps}
CHROMIUM_FORKS = {"edge", "brave", "opera", "vivaldi", "arc", "dia", "quark"}
TITLE_SEPARATOR = re.compile(r"\s+[-–—|·]\s+")
URL_TEXT = re.compile(r"\b(?:https?|file)://[^\s<>]+", re.IGNORECASE)
RESEARCH_MEDIA = re.compile(
    r"教程|论文|文献综述|学术讲座|毕业设计|软件教学|课程|"
    r"\b(?:tutorial|walkthrough|lecture|course|how.to|literature review|research paper)\b",
    re.IGNORECASE,
)
MAX_ACTIVITY_GAP = timedelta(seconds=15)
BROWSER_DISTRACTION_DOMAINS = (
    "bilibili.com", "b23.tv", "zhihu.com", "weibo.com", "weibo.cn", "douyin.com", "v2ex.com",
    "xiaohongshu.com", "xhslink.com", "taobao.com", "tmall.com", "jd.com", "meituan.com",
    "ele.me", "hupu.com", "tieba.baidu.com", "youtube.com", "youtu.be", "reddit.com", "redd.it",
    "iqiyi.com", "douyu.com", "steampowered.com", "steamcommunity.com", "twitch.tv", "netflix.com",
)
BROWSER_DISTRACTION_TITLES = re.compile(
    r"哔哩哔哩|知乎|微博|抖音|小红书|淘宝|天猫|京东|美团|饿了么|虎扑|贴吧|爱奇艺|斗鱼|"
    r"\b(?:bilibili|v2ex|youtube|reddit|steam|twitch|netflix)\b",
    re.IGNORECASE,
)

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _LastInputInfo(ctypes.Structure):
        _fields_ = (("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD))

    _user = ctypes.WinDLL("user32", use_last_error=True)
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _user.GetForegroundWindow.argtypes = ()
    _user.GetForegroundWindow.restype = wintypes.HWND
    _user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    _user.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    _user.GetWindowTextLengthW.restype = ctypes.c_int
    _user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user.GetWindowTextW.restype = ctypes.c_int
    _user.GetLastInputInfo.argtypes = (ctypes.POINTER(_LastInputInfo),)
    _user.GetLastInputInfo.restype = wintypes.BOOL
    _kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel.OpenProcess.restype = wintypes.HANDLE
    _kernel.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    )
    _kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel.CloseHandle.restype = wintypes.BOOL
    _kernel.GetTickCount.argtypes = ()
    _kernel.GetTickCount.restype = wintypes.DWORD


def _foreground_window() -> tuple[str, str] | None:
    if os.name != "nt":
        return None
    window = _user.GetForegroundWindow()
    pid = wintypes.DWORD()
    if not window or not _user.GetWindowThreadProcessId(window, ctypes.byref(pid)):
        return None
    query_limited_information = 0x1000
    process = _kernel.OpenProcess(query_limited_information, False, pid.value)
    if not process:
        return None
    try:
        image = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(image))
        if not _kernel.QueryFullProcessImageNameW(process, 0, image, ctypes.byref(size)):
            return None
    finally:
        _kernel.CloseHandle(process)
    caption = ctypes.create_unicode_buffer(_user.GetWindowTextLengthW(window) + 1)
    _user.GetWindowTextW(window, caption, len(caption))
    if _user.GetForegroundWindow() != window:
        return None
    return PureWindowsPath(image.value).name, caption.value


def _idle_seconds() -> float | None:
    if os.name != "nt":
        return None
    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(info)
    if not _user.GetLastInputInfo(ctypes.byref(info)):
        return None
    return ((_kernel.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def _span_time(span: dict, field: str) -> datetime | None:
    stamp = span.get(field)
    if isinstance(stamp, str):
        try:
            result = datetime.fromisoformat(stamp)
            return result if result.utcoffset() is not None else None
        except ValueError:
            pass
    return None


@dataclass(frozen=True)
class _Event:
    start: datetime
    end: datetime
    data: dict[str, Any]
    browser: str = ""


@dataclass(frozen=True)
class _Span:
    start: datetime
    end: datetime
    category: str
    app: str
    title: str
    gap: str = ""
    domain: str = ""
    confirmed: bool = True
    inferred: bool = False
    rule: ActivityRule | None = None

    @property
    def identity(self) -> tuple[str, str, str, str]:
        return self.category, self.app, self.title, self.domain


def _clip_spans(spans: Iterable[_Span], intervals: Iterable[tuple[datetime, datetime]]) -> Iterator[_Span]:
    windows = iter(intervals)
    window = next(windows, None)
    for span in spans:
        while window is not None and window[0] < span.end:
            begin = max(span.start, window[0])
            finish = min(span.end, window[1])
            if begin < finish:
                yield replace(span, start=begin, end=finish)
            if window[1] > span.end:
                break
            window = next(windows, None)
        if window is None:
            return


@dataclass(frozen=True)
class _RuleMatch:
    rule: ActivityRule
    key: str
    scope_key: str


def _ordered_rules(rules: list[ActivityRule]) -> tuple[_RuleMatch, ...]:
    rank = {"title": 1, "domain": 2, "app": 3}
    matches = [_RuleMatch(rule, rule.key, rule.scope.key if rule.scope else "") for rule in rules]
    return tuple(sorted(matches, key=lambda match: (
        0 if match.rule.scope else rank[match.rule.kind], -len(match.key),
        match.rule.scope is not None and match.rule.scope.kind == "app", -len(match.scope_key),
    )))


def _in_domain(domain: str, target: str) -> bool:
    return domain == target or domain.endswith("." + target)


def _activity_identity(app: str, title: str, domain: str) -> tuple[str, str, str]:
    return _app_name(app), title.casefold(), domain_key(domain)


def _suggested_rule(app: str, title: str, domain: str) -> dict | None:
    app_key = _app_name(app)
    family = BROWSER_FAMILY.get(app_key)
    if family:
        separators = list(TITLE_SEPARATOR.finditer(title))
        if separators and title[separators[-1].end():].strip().casefold() in BROWSER_APPS[family]:
            title = title[:separators[-1].start()]
    title = title.strip()
    if not title or len(title) > 400 or title.casefold() == app_key:
        return None
    if family and title.casefold() in BROWSER_APPS[family]:
        return None
    if domain and len(domain) <= 400:
        scope = {"kind": "domain", "value": domain}
    elif app_key and len(app) <= 400:
        scope = {"kind": "app", "value": app}
    else:
        return None
    return {"kind": "title", "value": title, "scope": scope}


def _span_overlaps(before: Iterator[_Span], after: Iterator[_Span]) -> Iterator[tuple[_Span, _Span, datetime, datetime]]:
    old, new = next(before, None), next(after, None)
    while old is not None and new is not None:
        start, end = max(old.start, new.start), min(old.end, new.end)
        if start < end:
            yield old, new, start, end
        if old.end == end:
            old = next(before, None)
        if new.end == end:
            new = next(after, None)


def _bridge_gaps(spans: list[_Span], end: datetime, distraction_ids: set[str]) -> Iterator[_Span]:
    for index, span in enumerate(spans):
        if not index or not span.gap or span.end - span.start > MAX_ACTIVITY_GAP:
            yield span
            continue
        previous = spans[index - 1]
        following = spans[index + 1] if index + 1 < len(spans) else None
        if previous.category in {"afk", "unknown"} or not previous.confirmed or previous.end != span.start:
            yield span
            continue
        if following and following.start == span.end and following.confirmed and following.category not in {"afk", "unknown"}:
            # When active windows switch, use the new window if the preceding one was a distraction.
            source = following if span.gap == "missing-window" and previous.category in distraction_ids else previous
        elif span.gap == "same-window" or (following is None and span.end == end):
            source = previous
        else:
            yield span
            continue
        yield replace(span, category=source.category, app=source.app, title=source.title, domain=source.domain, inferred=True)


def _matches_app(rules: list[re.Pattern], app: str) -> bool:
    filename = PureWindowsPath(app).name
    normalized = _app_name(app)
    return any(rule.search(filename) or rule.search(normalized) for rule in rules)


def _domain(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _visible_title(value: str) -> str:
    return URL_TEXT.sub(lambda match: _domain(match[0]) or "[URL]", value).strip()


def _browser_title(app: str, title: str) -> str:
    parts = TITLE_SEPARATOR.split(title)
    family = BROWSER_FAMILY.get(app)
    if family and len(parts) > 1 and parts[-1].casefold() in BROWSER_APPS[family]:
        return " - ".join(parts[:-1]).strip()
    return title.strip()


def _parse_events(items: list, start: datetime, end: datetime, browser: str = "") -> list[_Event]:
    events = []
    for item in items:
        try:
            begin = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
            if begin.utcoffset() is None:
                continue
            begin = begin.astimezone(timezone.utc)
            finish = begin + timedelta(seconds=item["duration"])
            data = item["data"]
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue
        if isinstance(data, dict) and max(begin, start) < min(finish, end):
            events.append(_Event(max(begin, start), min(finish, end), data, browser))
    return events


def _timeline(streams: dict[str, list[_Event]]) -> Iterator[tuple]:
    points = []
    for kind, events in streams.items():
        for index, event in enumerate(events):
            points.append((event.start, kind, index, event))
            points.append((event.end, kind, index, None))
    points.sort(key=lambda point: point[0])
    active: dict[str, dict[int, _Event]] = {kind: {} for kind in streams}
    previous = None
    for time, changes in groupby(points, key=lambda point: point[0]):
        if previous is not None:
            window = max(active["window"].values(), key=lambda event: event.start, default=None)
            statuses = {event.data.get("status") for event in active["afk"].values()
                        if isinstance(event.data.get("status"), str)}
            if window or statuses or time - previous <= MAX_ACTIVITY_GAP:
                yield previous, time, window, statuses, active["web"].values()
        for _, kind, index, event in changes:
            if event is None:
                active[kind].pop(index, None)
            else:
                active[kind][index] = event
        previous = time


def _browser_tab(app: str, window_title: str, tabs: Iterable[_Event]) -> _Event | None:
    family = BROWSER_FAMILY.get(app)
    if family is None:
        return None
    core_title = TITLE_SEPARATOR.split(window_title.casefold())
    if len(core_title) > 1 and core_title[-1] in BROWSER_APPS[family]:
        core_title.pop()
    core = " - ".join(core_title)
    is_generic = core in BROWSER_APPS[family] or not core
    matches = []
    for tab in tabs:
        title = _visible_title(str(tab.data.get("title") or "")).casefold()
        title_agrees = bool(title) and (title == core or title in core)
        if tab.browser == family and (title_agrees or is_generic):
            matches.append(tab)
        elif tab.browser == "chrome" and family in CHROMIUM_FORKS and title_agrees:
            # Chrome builds of the extension may be installed in an Edge or Brave browser.
            matches.append(tab)
    return max(matches, key=lambda tab: (tab.browser == family, tab.start), default=None)


class Activity:
    def __init__(self, config, *, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.transport = transport
        # Older saves wrote the built-in regexes into YAML, so classify those at the built-in priority.
        self.research = [re.compile(rule, re.IGNORECASE) for rule in config.research_patterns if rule not in RESEARCH_PATTERNS]
        self.slacking = [re.compile(rule, re.IGNORECASE) for rule in config.slack_patterns if rule not in SLACK_PATTERNS]
        self.writing_apps = [re.compile(rule, re.IGNORECASE) for rule in config.writing_apps]
        self.message_apps = [re.compile(rule, re.IGNORECASE) for rule in config.message_apps]
        self.message_grace_seconds = config.message_grace_minutes * 60
        self.rules = _ordered_rules(config.activity_rules)
        self.categories = (*config.activity_categories, *SYSTEM_CATEGORIES)
        self._categories = {category.id: category for category in self.categories}
        self._app_groups = {_app_name(app): group.id for group in self.categories for app in group.apps}
        self._title_groups = sorted(
            ((keyword.casefold(), group.id) for group in self.categories for keyword in group.title_keywords),
            key=lambda item: -len(item[0]),
        )
        self._domain_groups = sorted(
            ((domain, group.id) for group in self.categories for domain in group.domains),
            key=lambda item: -len(item[0]),
        )
        self._distraction_ids = {group.id for group in self.categories if group.role == "distraction"}
        self._preview_documents: tuple[datetime, set[str]] | None = None

    def role(self, category: str) -> str:
        group = self._categories.get(category_id(category))
        return group.role if group else "neutral"

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.config.aw_url.rstrip("/") + "/api/0/",
            timeout=3.0,
            transport=self.transport,
            trust_env=False,
        )

    def _discover(self, client: httpx.Client) -> tuple[dict, dict]:
        health = dict(connected=False, available=False, afk_available=False,
                      browser_available=False, hostname=None)
        watchers: dict[str, list] = {kind: [] for kind in WATCHERS.values()}
        try:
            response = client.get("buckets/")
            response.raise_for_status()
            buckets = response.json()
            if not isinstance(buckets, dict):
                raise ValueError("Unexpected ActivityWatch response")
        except (httpx.HTTPError, ValueError):
            health["error"] = "无法读取 ActivityWatch 的本地数据"
            return health, watchers

        rows = [(bucket, meta) for bucket, meta in sorted(buckets.items()) if isinstance(meta, dict)]
        windows = [(bucket, str(meta.get("hostname") or "")) for bucket, meta in rows
                   if meta.get("type") == "currentwindow"]
        configured = self.config.aw_hostname
        local = gethostname().casefold()
        chosen_host = configured or next((host for _, host in windows if host.casefold() == local), "")
        if not chosen_host and windows:
            try:
                response = client.get("info")
                response.raise_for_status()
                chosen_host = str(response.json().get("hostname") or "")
            except (AttributeError, httpx.HTTPError, ValueError):
                pass
        host_key = chosen_host.casefold()
        for bucket, meta in rows:
            kind = WATCHERS.get(meta.get("type"))
            bucket_host = str(meta.get("hostname") or "").casefold()
            if not kind or not chosen_host:
                continue
            if kind == "web":
                prefix = "aw-watcher-web-"
                if not bucket.startswith(prefix):
                    continue
                browser = bucket.removeprefix(prefix).split("_", 1)[0].split("-synced-from-", 1)[0]
                legacy_local = (not configured or host_key == local) and bucket_host in {"", "unknown", "local"}
                if bucket_host == host_key or (legacy_local and "-synced-from-" not in bucket):
                    watchers[kind].append((bucket, browser))
            elif bucket_host == host_key:
                watchers[kind].append(bucket)

        # Use one window and one AFK stream per host to avoid duplicate measurements.
        for kind in ("window", "afk"):
            canonical = f"aw-watcher-{kind}_{host_key}"
            watchers[kind].sort(key=lambda bucket: bucket.casefold() != canonical)
            watchers[kind] = watchers[kind][:1]
        health.update(connected=True, available=bool(watchers["window"]),
                      afk_available=bool(watchers["afk"]), browser_available=bool(watchers["web"]),
                      hostname=chosen_host or None)
        if not health["available"]:
            health["error"] = "没有找到当前设备的窗口记录，请确认 ActivityWatch 的监控器已启动"
        return health, watchers

    def check(self) -> dict:
        with self._client() as client:
            health, _ = self._discover(client)
        return health

    @staticmethod
    def _events(client: httpx.Client, bucket: str, start: datetime, end: datetime,
                browser: str = "") -> list[_Event] | None:
        try:
            response = client.get(f"buckets/{quote(bucket, safe='')}/events",
                                  params={"start": start.isoformat(), "end": end.isoformat()})
            response.raise_for_status()
            data = response.json()
            if isinstance(data, list):
                return _parse_events(data, start, end, browser)
        except (httpx.HTTPError, ValueError):
            pass
        return None

    def _document_names(self) -> set[str]:
        selected = getattr(self.config, "paper_file", None)
        if selected is not None:
            return {selected.name.casefold(), selected.stem.casefold()}
        if getattr(self.config, "single_document_only", False):
            return set()
        names = set()
        try:
            for path in Tracker(self.config)._files():
                if path.suffix.casefold() == ".docx":
                    names.update((path.name.casefold(), path.stem.casefold()))
        except OSError:
            # A disconnected drive needn't prevent classification of other windows.
            pass
        return names

    @staticmethod
    def _explicit_rule(app: str, title: str, domain: str, rules: tuple[_RuleMatch, ...]) -> ActivityRule | None:
        if not rules:
            return None
        for match in rules:
            rule, key = match.rule, match.key
            if rule.kind == "title" and key in title:
                if rule.scope:
                    matches_scope = app == match.scope_key if rule.scope.kind == "app" else _in_domain(domain, match.scope_key)
                    if not matches_scope:
                        continue
                return rule
            if rule.kind == "domain" and _in_domain(domain, key):
                return rule
            if rule.kind == "app" and app == key:
                return rule
        return None

    def _classify(self, app: str, title: str, browser_host: str, names: set[str],
                  rules: tuple[_RuleMatch, ...] | None = None) -> tuple[str, ActivityRule | None]:
        word = _matches_app(self.writing_apps, app)
        if word:
            document = re.sub(
                r"\s*[-–—|·]\s*(?:microsoft\s+word|word|wps(?:\s*office)?(?:\s*文字)?)$", "", title.casefold().strip(),
            ).strip("* ")
            # Strip known cloud/sync decorations only. Matching a substring would count
            # “论文_旧版.docx” as writing whenever “论文.docx” was selected.
            caption = re.sub(r"^(?:[\[(（【](?:云文档|只读|共享|协作)[\])）】]\s*)+", "", document).strip("* ")
            caption = re.sub(r"\s+[-–—|·]\s+(?:已保存|保存中|云文档|只读)$", "", caption)
            without_status = re.sub(
                r"(?:\s*[\[(（【](?:兼容模式|只读|云文档|受保护的视图|已保存|保存中|共享|协作|"
                r"read-only|compatibility mode|protected view)[\])）】])+$", "", caption,
            ).strip("* ")
            if document in names or caption in names or without_status in names:
                return "writing", None
        app_key = _app_name(app)
        title_key, domain = title.casefold(), domain_key(browser_host)
        explicit = self._explicit_rule(app_key, title_key, domain, self.rules if rules is None else rules)
        if explicit and explicit.kind != "app":
            return self._manual_category(explicit), explicit
        for keyword, group in self._title_groups:
            if keyword in title_key:
                return group, None
        for host, group in self._domain_groups:
            if _in_domain(domain, host):
                return group, None
        values = app, app_key, title, browser_host
        if "office" in self._categories and any(pattern.search(value) for pattern in self.research for value in values):
            return "office", None
        if any(pattern.search(value) for pattern in self.slacking for value in values):
            return "slacking", None
        if (app_key in BROWSER_FAMILY and not RESEARCH_MEDIA.search(title) and
                (BROWSER_DISTRACTION_TITLES.search(title) or
                 any(_in_domain(domain, host) for host in BROWSER_DISTRACTION_DOMAINS))):
            return "slacking", None
        if explicit:
            return self._manual_category(explicit), explicit
        group = self._app_groups.get(app_key)
        if group is None and app_key.startswith("paper-whip-"):
            group = self._app_groups.get("paper-whip-desktop")
        return group or "unknown", None

    def _manual_category(self, rule: ActivityRule) -> str:
        group = category_id(rule.category)
        return group if group in self._categories else "unknown"

    def live_category(self, now: datetime, *, observed: dict | None = None, afk: bool = False) -> str | None:
        """Preview the local foreground category with no ActivityWatch queries."""
        configured_host = self.config.aw_hostname
        if configured_host and configured_host.casefold() != gethostname().casefold():
            return None
        if not configured_host and urlsplit(self.config.aw_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
            return None
        foreground = _foreground_window()
        if foreground is None:
            return None

        observed = observed or {}
        if afk:
            idle = _idle_seconds()
            afk_start = _span_time(observed, "start") if observed.get("category") == "afk" else None
            resume_after = afk_start + timedelta(seconds=0.5) if afk_start else now - timedelta(seconds=5)
            last_input = now - timedelta(seconds=idle) if idle is not None else None
            if last_input is None or last_input <= resume_after:
                return "afk"

        app, raw_title = foreground
        app_key, title = _app_name(app), _visible_title(raw_title)
        domain = ""
        if app_key in BROWSER_FAMILY:
            visible_url = URL_TEXT.search(raw_title)
            domain = _domain(visible_url[0]) if visible_url else ""
            if not domain:
                domain = self._preview_domain(app_key, title, observed, now)
        names = self._preview_document_names(now) if _matches_app(self.writing_apps, app) else set()
        category, _ = self._classify(app, title, domain, names)
        return category

    def _preview_document_names(self, now: datetime) -> set[str]:
        if self.config.paper_file or self.config.single_document_only:
            return self._document_names()
        # Legacy directory mode can contain many files. Only refresh its lookup periodically.
        cached = self._preview_documents
        if cached is None or now - cached[0] >= timedelta(seconds=30) or now < cached[0]:
            cached = (now, self._document_names())
            self._preview_documents = cached
        return cached[1]

    def _preview_domain(self, app: str, title: str, observed: dict, now: datetime) -> str:
        browser_title = _browser_title(app, title).casefold()
        family = BROWSER_FAMILY[app]
        if not browser_title or browser_title in BROWSER_APPS[family] or not observed.get("domain"):
            return ""
        if (observed.get("inferred") or not observed.get("confirmed", True) or
                app != _app_name(str(observed.get("app") or "")) or
                browser_title != _browser_title(app, str(observed.get("title") or "")).casefold()):
            return ""
        end = _span_time(observed, "end")
        if end is not None and timedelta(0) <= now - end <= timedelta(seconds=self.config.poll_seconds + 15):
            return str(observed["domain"])
        return ""

    def _read_streams(self, start: datetime, end: datetime) -> tuple[dict, dict[str, list[_Event]] | None]:
        fetch_start = start - MAX_ACTIVITY_GAP
        with self._client() as client:
            health, watchers = self._discover(client)
            if not health["available"] or start >= end:
                return health, None
            window = self._events(client, watchers["window"][0], fetch_start, end)
            if window is None:
                health.update(available=False, error="无法读取 ActivityWatch 窗口记录")
                return health, None
            afk = self._events(client, watchers["afk"][0], fetch_start, end) if watchers["afk"] else None
            health["afk_available"] = afk is not None
            web = [self._events(client, bucket, fetch_start, end, browser)
                   for bucket, browser in watchers["web"]]
            health["browser_available"] = any(events is not None for events in web)
        return health, {"window": window, "afk": afk or [], "web": [event for events in web if events for event in events]}

    def _stream_names(self, streams: dict[str, list[_Event]]) -> set[str]:
        return self._document_names() if any(
            _matches_app(self.writing_apps, str(event.data.get("app") or "")) for event in streams["window"]
        ) else set()

    def _classified_spans(self, streams: dict[str, list[_Event]], end: datetime, names: set[str],
                          rules: tuple[_RuleMatch, ...]) -> Iterator[_Span]:
        spans: list[_Span] = []

        def record(begin: datetime, finish: datetime, category: str, app: str, title: str,
                   telemetry_gap: str = "", domain: str = "", *, confirmed: bool = True,
                   rule: ActivityRule | None = None) -> None:
            if begin >= finish:
                return
            span = _Span(begin, finish, category, app, title, telemetry_gap, domain, confirmed, rule=rule)
            if spans:
                previous = spans[-1]
                if (previous.end == begin and previous.identity == span.identity and
                        previous.gap == telemetry_gap and previous.confirmed == confirmed):
                    spans[-1] = replace(previous, end=finish)
                    return
            spans.append(span)

        confirmed_window, confirmed_tab = None, None
        for begin, finish, event, statuses, tabs in _timeline(streams):
            app = PureWindowsPath(str(event.data.get("app") or "")).name if event else ""
            raw_title = str(event.data.get("title") or "") if event else ""
            title = _visible_title(raw_title)
            app_key = _app_name(app)
            tab = _browser_tab(app_key, title, tabs)
            if "afk" in statuses:
                confirmed_window, confirmed_tab = None, None
                record(begin, finish, "afk", "", "")
            elif "not-afk" not in statuses or not app:
                gap = ""
                if app and event is confirmed_window and tab is confirmed_tab and not statuses:
                    gap = "same-window"
                else:
                    confirmed_window, confirmed_tab = None, None
                    if event is None:
                        gap = "missing-window"
                record(begin, finish, "unknown", app, title, gap, confirmed=False)
            else:
                confirmed_window, confirmed_tab = event, tab
                url = (tab.data.get("url") if tab else event.data.get("url")) if app_key in BROWSER_FAMILY else ""
                browser_host = _domain(str(url or ""))
                if not browser_host and app_key in BROWSER_FAMILY:
                    url_match = URL_TEXT.search(raw_title)
                    if url_match:
                        browser_host = _domain(url_match[0])
                if tab and tab.data.get("title"):
                    title = _visible_title(str(tab.data["title"]))
                category, rule = self._classify(app, title, browser_host, names, rules)
                record(begin, finish, category, app, title, domain=browser_host, rule=rule)
        yield from _bridge_gaps(spans, end, self._distraction_ids)

    def get(self, start: datetime, end: datetime, *, include_sources: bool = False,
            intervals: Iterable[tuple[datetime, datetime]] | None = None) -> dict:
        """Optionally restrict the timeline to sorted, disjoint supervision intervals."""
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError("ActivityWatch 查询时间需要包含时区")
        display_tz = start.tzinfo
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        result = dict(available=True, browser_available=False, seconds=dict.fromkeys(self._categories, 0.0),
                      entries=[], spans=[])
        if intervals is None:
            windows = [(start, end)]
        else:
            windows = []
            for first, last in intervals:
                begin = max(start, first.astimezone(timezone.utc))
                finish = min(end, last.astimezone(timezone.utc))
                if begin < finish:
                    windows.append((begin, finish))
            if not windows:
                return result
        health, streams = self._read_streams(windows[0][0], windows[-1][1])
        result.update(health)
        if streams is None:
            return result
        totals: dict[tuple[str, str, str, str], float] = defaultdict(float)
        classified = self._classified_spans(streams, windows[-1][1], self._stream_names(streams), self.rules)
        for span in _clip_spans(classified, windows):
            seconds = (span.end - span.start).total_seconds()
            result["seconds"][span.category] += seconds
            if span.app or span.title:
                totals[span.identity] += seconds
            timeline_entry = dict(start=span.start.astimezone(display_tz).isoformat(),
                                  end=span.end.astimezone(display_tz).isoformat(), category=span.category,
                                  app=span.app, title=span.title, domain=span.domain)
            if span.gap:
                timeline_entry["telemetry_gap"] = span.gap
            if not span.confirmed:
                timeline_entry["confirmed"] = False
            if span.inferred:
                timeline_entry["inferred"] = True
            if (span.confirmed and span.category in self._distraction_ids and
                    (_app_name(span.app) in MESSAGE_APPS or _matches_app(self.message_apps, span.app))):
                timeline_entry["reminder_grace_seconds"] = self.message_grace_seconds
            if include_sources:
                timeline_entry["source"] = self._review_source(span)
            result["spans"].append(timeline_entry)
        result["entries"] = [dict(category=key[0], app=key[1], title=key[2], seconds=seconds)
                             for key, seconds in sorted(totals.items(), key=lambda item: (-item[1], item[0]))]
        return result

    def recent(self, now: datetime, limit: int = 35) -> dict:
        evidence = self.get(now - timedelta(hours=24), now)
        activities = []
        seen = set()
        for span in reversed(evidence["spans"]):
            if not span["app"] or span.get("telemetry_gap"):
                continue
            key = _app_name(span["app"]), span["domain"], span["title"]
            if key in seen:
                continue
            seen.add(key)
            activities.append({"app": span["app"], "title": span["title"], "domain": span["domain"] or None,
                               "category": span["category"], "at": span["end"]})
            if len(activities) >= limit:
                break
        return {"activities": activities, "browser_available": evidence["browser_available"]}

    def _review_source(self, span: _Span) -> dict:
        if span.category == "writing":
            return {"kind": "tracked"}
        if span.rule:
            return {"kind": "custom", "rule": span.rule.model_dump(mode="json")}
        values = span.app, _app_name(span.app), span.title, span.domain
        if any(pattern.search(value) for pattern in (*self.research, *self.slacking) for value in values):
            return {"kind": "custom"}
        return {"kind": "unknown" if span.category == "unknown" else "default"}

    def review(self, now: datetime) -> dict:
        start = datetime.combine(now.date(), time.min, now.tzinfo)
        evidence = self.get(start, now, include_sources=True)
        activities = {}
        for span in reversed(evidence["spans"]):
            if not span["app"] or span.get("telemetry_gap") or not span.get("confirmed", True):
                continue
            app, title = span["app"], span["title"]
            identity = _activity_identity(app, title, span["domain"])
            category, domain = span["category"], identity[2]
            key = identity, category
            if key not in activities:
                activities[key] = dict(
                    app=app, title=title, domain=domain or None, category=category, seconds=0.0, at=span["end"],
                    source=span["source"],
                    suggested_rule=None if category == "writing" else _suggested_rule(app, title, domain),
                )
            activities[key]["seconds"] += (datetime.fromisoformat(span["end"]) - datetime.fromisoformat(span["start"])).total_seconds()
        return {
            "available": evidence["available"], "browser_available": evidence["browser_available"],
            "activities": list(activities.values()),
        }

    def preview(self, now: datetime, rules: list[ActivityRule], target: ActivityRule | None = None) -> dict:
        if now.utcoffset() is None:
            raise ValueError("ActivityWatch 查询时间需要包含时区")
        start = datetime.combine(now.date(), time.min, now.tzinfo).astimezone(timezone.utc)
        end = now.astimezone(timezone.utc)
        health, streams = self._read_streams(start, end)
        result = dict(available=health["available"], matched_count=0, matched_seconds=0.0,
                      changed_count=0, changed_seconds=0.0, examples=[])
        if streams is None:
            return result

        names = self._stream_names(streams)
        next_rules = _ordered_rules(rules)
        before = self._classified_spans(streams, end, names, self.rules)
        after = self._classified_spans(streams, end, names, next_rules)
        changed = {}
        matched = set()
        target_identity = target.identity if target is not None else None
        for old, new, begin, finish in _span_overlaps(before, after):
            begin = max(start, begin)
            if begin >= finish or not old.app or not old.confirmed or not new.confirmed or old.gap or new.gap:
                continue
            seconds = (finish - begin).total_seconds()
            identity = _activity_identity(new.app, new.title, new.domain)
            if target_identity is not None and new.rule and new.rule.identity == target_identity:
                matched.add(identity)
                result["matched_seconds"] += seconds
            if old.category != new.category:
                key = identity, old.category, new.category
                example = changed.setdefault(key, dict(
                    app=new.app, title=new.title, domain=identity[2] or None, category=old.category,
                    next_category=new.category, seconds=0.0,
                ))
                example["at"] = finish.astimezone(now.tzinfo).isoformat()
                example["seconds"] += seconds
                result["changed_seconds"] += seconds
        result.update(matched_count=len(matched), changed_count=len({key[0] for key in changed}),
                      examples=sorted(changed.values(), key=lambda item: -item["seconds"])[:5])
        return result

    def unclassified(self, now: datetime, limit: int = 20) -> dict:
        start = datetime.combine(now.date(), time.min, now.tzinfo)
        evidence = self.get(start, now)
        activities = {}
        for span in evidence["spans"]:
            if span["category"] != "unknown" or not span.get("confirmed", True) or not span["app"]:
                continue
            app, title = span["app"], span["title"]
            app_key = _app_name(app)
            domain = domain_key(span["domain"])
            browser_title = _browser_title(app_key, title) if app_key in BROWSER_FAMILY else ""
            if domain and len(domain) <= 400:
                kind, pattern = "domain", domain
            elif browser_title and len(browser_title) <= 400:
                kind, pattern = "title", browser_title
            else:
                kind, pattern = "app", app
            if not pattern or len(pattern) > 400:
                continue
            key = kind, pattern.casefold()
            group = activities.setdefault(key, dict(app=app, title=title, domain=domain or None,
                                                    kind=kind, pattern=pattern, seconds=0.0))
            group["seconds"] += (datetime.fromisoformat(span["end"]) - datetime.fromisoformat(span["start"])).total_seconds()
        return {"activities": sorted(activities.values(), key=lambda item: -item["seconds"])[:limit],
                "available": evidence["available"], "browser_available": evidence["browser_available"]}

    def daily_totals(self, now: datetime, days: int, *,
                     intervals: Iterable[tuple[datetime, datetime]] | None = None) -> dict:
        if now.utcoffset() is None or days < 1:
            raise ValueError("活动历史需要带时区的时间和正数天数")
        first = now.date() - timedelta(days=days - 1)
        dates = [first + timedelta(days=offset) for offset in range(days)]
        start = datetime.combine(first, time.min, now.tzinfo)
        boundaries = [datetime.combine(day, time.min, now.tzinfo).timestamp() for day in dates]
        boundaries.append(now.timestamp())
        totals = [{"date": day.isoformat(), "seconds": dict.fromkeys(self._categories, 0.0)} for day in dates]
        if intervals is not None:
            intervals = tuple(intervals)
            windows = [(begin.timestamp(), end.timestamp()) for begin, end in intervals]
            for row, first, last in zip(totals, boundaries, boundaries[1:]):
                row["supervised_seconds"] = sum(max(0.0, min(end, last) - max(begin, first)) for begin, end in windows)
        evidence = self.get(start, now, intervals=intervals)
        for span in evidence["spans"]:
            begin = max(boundaries[0], datetime.fromisoformat(span["start"]).timestamp())
            end = min(boundaries[-1], datetime.fromisoformat(span["end"]).timestamp())
            bucket = bisect_right(boundaries, begin) - 1
            while begin < end:
                next_boundary = min(end, boundaries[bucket + 1])
                totals[bucket]["seconds"][span["category"]] += next_boundary - begin
                begin = next_boundary
                bucket += 1
        return {"available": evidence["available"], "days": totals}
