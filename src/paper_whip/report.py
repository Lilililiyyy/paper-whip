import logging
import re
import tempfile
from contextlib import closing
from datetime import date, datetime, time, timedelta
from pathlib import Path

from .activity_categories import category_id
from .coach import feedback
from .config import Settings
from .llm import LanguageModel
from .notifier import push_report
from .progress import artifact_progress, progress
from .sqlite_db import connect as connect_db

log = logging.getLogger(__name__)
COUNTS = {"total": "等效字数", "chinese": "中文字符", "english": "英文单词", "tables": "表格", "images": "文内图片", "equations": "公式"}


def _inline(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]<>()!#|])", r"\\\1", " ".join(value.split()))


def _minutes(seconds: float) -> str:
    return f"{seconds / 60:.1f} 分钟"


def _media_goal_lines(artifacts: dict) -> list[str]:
    media = []
    for name, label, unit in (("images", "图片", "张"), ("tables", "表格", "个")):
        metric = artifacts["metrics"][name]
        if metric["target"]:
            media.append(f"- {label}累计 {metric['current']:,} / {metric['target']:,} {unit}，今日净增 {metric['delta']:+,}")
    if not media:
        return []
    overall = artifacts["overall"]
    today = artifacts["today"]
    summary = f"总体进度 {overall:.0%}"
    if today is not None:
        summary = f"今日综合进度 {today:.0%}，{summary}"
    return [f"- {summary}", *media]


def _section_changes(current: dict, previous: dict) -> list[tuple[str, str, dict[str, int]]]:
    def sections(stats):
        return {
            (item["document"], str(item.get("path", item["name"]))): item
            for item in stats.get("sections", [])
        }

    before, after = sections(previous), sections(current)
    result = []
    for key in dict.fromkeys([*after, *before]):
        old, new = before.get(key, {}), after.get(key, {})
        deltas = {metric: new.get(metric, 0) - old.get(metric, 0) for metric in COUNTS}
        if any(deltas.values()):
            result.append(((new or old)["name"], key[0], deltas))
    return result


class Reports:
    def __init__(self, config: Settings, tracker, activity, model: LanguageModel, *, supervision=None):
        self.config = config
        self.tracker = tracker
        self.activity = activity
        self.model = model
        self.supervision = supervision
        self.directory = config.reports_dir
        self.directory.mkdir(parents=True, exist_ok=True)
        config.document_data_dir.mkdir(parents=True, exist_ok=True)
        self.database = config.document_data_dir / "reports.sqlite3"
        with closing(self._connect(wal=True)) as database, database:
            database.execute("CREATE TABLE IF NOT EXISTS reports (day TEXT PRIMARY KEY, generated_at TEXT NOT NULL, final INTEGER NOT NULL, pushed INTEGER NOT NULL)")

    def _connect(self, *, wal: bool = False):
        return connect_db(self.database, timeout=max(45, self.config.llm_timeout + 20), wal=wal)

    def _path(self, day: date) -> Path:
        return self.directory / f"{day.isoformat()}.md"

    def list_dates(self) -> list[str]:
        return sorted((path.stem for path in self.directory.glob("????-??-??.md") if self._valid_report(path)), reverse=True)

    @staticmethod
    def _valid_report(path: Path) -> bool:
        try:
            return date.fromisoformat(path.stem).isoformat() == path.stem and path.is_file() and not path.is_symlink()
        except ValueError:
            return False

    def read(self, day: date) -> str | None:
        path = self._path(day)
        if not self._valid_report(path):
            return None
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    def due(self, now: datetime) -> list[date]:
        if self.supervision is None:
            return []
        today = now.astimezone(self.config.tz).date()
        start = today - timedelta(days=self.config.backfill_days)
        midnight = datetime.combine(today, time.min, self.config.tz)
        intervals = self.supervision.intervals(datetime.combine(start, time.min, self.config.tz), midnight)
        if not intervals:
            return []
        with closing(self._connect()) as database, database:
            rows = {key: (final, pushed) for key, final, pushed in database.execute("SELECT day, final, pushed FROM reports WHERE day >= ?", (start.isoformat(),))}
        result = []
        push_pending = bool(self.config.webhook_kind and self.config.webhook_url)
        for offset in range((today - start).days):
            day = start + timedelta(days=offset)
            begin = datetime.combine(day, time.min, self.config.tz)
            finish = datetime.combine(day + timedelta(days=1), time.min, self.config.tz)
            if not any(first < finish and last > begin for first, last in intervals):
                continue
            recorded = rows.get(day.isoformat())
            if recorded is None or not self._path(day).is_file():
                result.append(day)
                continue
            final, pushed = recorded
            if not final or (push_pending and not pushed):
                result.append(day)
        return result

    def _payload(self, day: date, stats: dict, activities: dict, numbers: dict, artifacts: dict,
                 sections: list, categories: dict, counts: dict) -> tuple[dict, dict]:
        redact = self.model.redact
        diff_mode = self.config.privacy_mode == "diff"
        payload = {
            "日期": day.isoformat(),
            "进度": numbers,
            "综合进度": artifacts,
            "文档增量": {label: stats["current"][field] - stats["previous"][field] for field, label in COUNTS.items()},
            "图表目录增量": {field: len(stats.get(field, [])) for field in ("assets_added", "assets_changed", "assets_removed")},
            "变化章节": [
                {"章节": redact(name)[:140] if diff_mode else f"章节 {index}", "净增": deltas["total"],
                 **{f"{COUNTS[field]}净增": deltas[field] for field in ("images", "tables") if deltas[field]}}
                for index, (name, _, deltas) in enumerate(sections[:40], 1)
            ],
            "活动分钟": [{"分类": redact(group.name), "分钟": round(counts[key] / 60, 1)} for key, group in categories.items()],
            "语气": self.config.persona,
        }
        entries = {}
        if self.config.share_activity_titles:
            candidates = [
                entry for entry in activities["entries"]
                if (entry["category"] == "unknown" or categories[entry["category"]].role == "distraction")
                and entry.get("title")
            ]
            entries = dict(enumerate(sorted(candidates, key=lambda entry: entry["seconds"], reverse=True)[:15], 1))
            payload["待确认活动"] = [
                {"id": key, "标题": redact(entry["title"])[:160], "分类": redact(categories[entry["category"]].name),
                 "分钟": round(entry["seconds"] / 60, 1)}
                for key, entry in entries.items()
            ]
        if diff_mode and self.config.max_diff_chars:
            lines = (line for line in stats["diff"].splitlines() if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- ")))
            diff = redact("\n".join(lines))
            payload["净差异摘录"] = diff[:self.config.max_diff_chars]
            payload["净差异已截断"] = len(diff) > self.config.max_diff_chars
        return payload, entries

    def _render(self, day: date, now: datetime, use_ai: bool, cancelled=None, *, require_activity: bool = False) -> str:
        start = datetime.combine(day, time.min, self.config.tz)
        end = min(now, datetime.combine(day + timedelta(days=1), time.min, self.config.tz))
        include_diff = use_ai and self.model.enabled and self.config.privacy_mode == "diff"
        activity = self.activity
        supervised = None
        if self.supervision is None:
            stats = self.tracker.day(day, include_diff=include_diff)
            activities = activity.get(start, end)
        else:
            stats = self.tracker.day(day, include_diff=include_diff, as_of=now)
            intervals = self.supervision.intervals(start, end)
            supervised = sum(last.timestamp() - first.timestamp() for first, last in intervals)
            activities = activity.get(start, end, intervals=intervals)
            if require_activity and supervised and not activities["available"]:
                raise RuntimeError("ActivityWatch 暂不可用，等待恢复后归档监督活动。")
        categories = {group.id: group for group in activity.categories}
        counts = dict.fromkeys(categories, 0.0)
        for key, seconds in activities["seconds"].items():
            group_id = category_id(key)
            counts[group_id if group_id in counts else "unknown"] += seconds
        current, previous = stats["current"], stats["previous"]
        numbers = progress(self.config, day, current["total"], previous["total"])
        artifacts = artifact_progress(self.config, day, current, previous)
        sections = _section_changes(current, previous)
        ai = {}
        entries = {}
        if use_ai and self.model.enabled and not (cancelled and cancelled()):
            payload, entries = self._payload(day, stats, activities, numbers, artifacts, sections, categories, counts)
            if supervised is not None:
                payload["监督分钟"] = round(supervised / 60, 1)
            ai = self.model.review(payload)
        suggestions = []
        choices = ai.get("research_ids", [])
        if isinstance(choices, list):
            for key in dict.fromkeys(value for value in choices if type(value) is int and value in entries):
                suggestions.append(_inline(self.model.redact(entries[key]["title"]))[:160])
        lines = [f"# 论文日报 · {day.isoformat()}", "", "## 核心进度", ""]
        lines.append(f"- 今日净增 **{numbers['delta']:+,}** 等效字（中文 {current['chinese'] - previous['chinese']:+,}，英文 {current['english'] - previous['english']:+,}）")
        if numbers["target"]:
            lines.append(f"- 累计 {numbers['current']:,} / {numbers['target']:,} 等效字，完成 {numbers['completion']:.0%}")
        else:
            lines.append(f"- 累计 {numbers['current']:,} 等效字")
        lines.extend(_media_goal_lines(artifacts))
        if numbers["deadline"]:
            days = numbers["days_to_deadline"]
            status = f"距截止 {days} 天" if days >= 0 else f"已超过截止日 {-days} 天"
            lines.append(f"- 截止日 {numbers['deadline']}，{status}")
        if numbers["daily_goal"] is not None:
            lines.append(f"- 今日目标 {numbers['daily_goal']:,}，距目标还差 {numbers['shortfall']:,} 字")
        if numbers["next_daily_goal"] is not None:
            lines.append(f"- 从明天起日均需净增 {numbers['next_daily_goal']:,} 字")

        lines.extend(["", "## 今日实质产出", ""])
        if sections:
            for name, document, deltas in sections[:40]:
                changes = [f"{deltas['total']:+,} 字"]
                changes.extend(f"{COUNTS[field]} {deltas[field]:+,}" for field in ("images", "tables", "equations") if deltas[field])
                lines.append(f"- {_inline(name)}（{_inline(document)}）" + "，".join(changes))
        elif stats["files_changed"]:
            lines.append(f"- {len(stats['files_changed'])} 份 Word 文档发生变化，章节字数与图表计数持平。")
        else:
            lines.append("- 暂无可比较的 Word 保存变化。首次发现的稿件作为基线。")
        lines.append("- " + "，".join(f"{COUNTS[field]} {current[field] - previous[field]:+d}" for field in ("tables", "images", "equations")))
        for key, label in (("assets_added", "新增"), ("assets_changed", "更新"), ("assets_removed", "移除")):
            if assets := stats.get(key):
                listed = "、".join(_inline(name) for name in assets[:12])
                lines.append(f"- {label}目录资料 {len(assets)} 项，{listed}")
        used_ai = False
        findings = ai.get("findings")
        if isinstance(findings, list):
            for item in findings[:3]:
                if isinstance(item, str) and item.strip():
                    lines.append(f"- {_inline(self.model.redact(item))[:400]}")
                    used_ai = True

        lines.extend(["", "## 监督活动" if supervised is not None else "## 时间账本", ""])
        observed = sum(counts.values())
        if supervised is not None and supervised > 0:
            lines.append(f"- 监督时长 {_minutes(supervised)}")
        if supervised == 0:
            lines.append("当天暂无已开启的监督时段。")
        elif not activities["available"] or not observed:
            lines.append("该时段暂无可用的 ActivityWatch 记录。")
        else:
            lines.extend(f"- {_inline(group.name)} {_minutes(counts[key])}（{counts[key] / observed:.0%}）"
                         for key, group in categories.items())
            observed_slacking = (span for span in activities["spans"]
                                 if activity.role(span["category"]) == "distraction" and not span.get("inferred"))
            longest = max(observed_slacking,
                          key=lambda span: (datetime.fromisoformat(span["end"]) - datetime.fromisoformat(span["start"])).total_seconds(),
                          default=None)
            if longest:
                first = datetime.fromisoformat(longest["start"]).astimezone(self.config.tz)
                last = datetime.fromisoformat(longest["end"]).astimezone(self.config.tz)
                lines.append(f"- 本地规则标记的最长分心时段 {first:%H:%M}–{last:%H:%M}")
            if suggestions:
                lines.append("- AI 建议复核这些可能与科研相关的活动 " + "、".join(suggestions))
                used_ai = True

        mentor = ai.get("mentor")
        if isinstance(mentor, str) and mentor.strip():
            used_ai = True
        else:
            added = any(artifacts["metrics"][field]["delta"] > 0 for field in ("words", "images", "tables"))
            mentor, _ = feedback(self.config, "progress" if added else "rest", numbers)
        tomorrow = ai.get("tomorrow")
        if isinstance(tomorrow, str) and tomorrow.strip():
            used_ai = True
        else:
            tomorrow = f"打开 Word，在「{sections[0][0]}」下面为下一段写一句主旨句并保存。" if sections else "打开 Word，选一个待完成的小节，写下一句能说明本节目标的话并保存。"
        review_mode = "云端辅助复盘" if used_ai else "本地规则复盘"
        lines.extend(["", "## 导师点评", "", _inline(self.model.redact(mentor))[:400], "",
                      "## 明天打开 Word 的第一步", "", _inline(self.model.redact(tomorrow))[:400], "",
                      f"生成时间 {now:%Y-%m-%d %H:%M} · {review_mode}", ""])
        return "\n".join(lines)

    def generate(self, day: date, *, force: bool = False, use_ai: bool = True, push: bool = False,
                 now: datetime | None = None, cancelled=None) -> Path:
        now = (now or datetime.now(self.config.tz)).astimezone(self.config.tz)
        if day > now.date():
            raise ValueError("只能生成当天或过去的日报")
        path = self._path(day)
        key = day.isoformat()
        final = day < now.date()
        push_content = None
        with closing(self._connect()) as database, database:
            database.execute("BEGIN IMMEDIATE")
            row = database.execute("SELECT final, pushed FROM reports WHERE day = ?", (key,)).fetchone()
            already_pushed = bool(row and row[1])
            content = self.read(day)
            if row and row[0] and not final and content is not None:
                return path
            if force or content is None or row is None or (final and not row[0]):
                content = self._render(day, now, use_ai, cancelled, require_activity=final and not force)
                if cancelled and cancelled():
                    return path
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(content)
                try:
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
                database.execute("INSERT INTO reports VALUES (?, ?, ?, ?) ON CONFLICT(day) DO UPDATE SET generated_at=excluded.generated_at, final=excluded.final", (key, now.isoformat(), final, already_pushed))
            if push and not already_pushed:
                push_content = content
        if push_content is not None and not (cancelled and cancelled()):
            with closing(self._connect()) as database, database:
                database.execute("BEGIN IMMEDIATE")
                if not database.execute("SELECT pushed FROM reports WHERE day = ?", (key,)).fetchone()[0]:
                    if self.config.privacy_mode == "metadata_only":
                        cutoff = {"as_of": now} if self.supervision is not None else {}
                        stats = self.tracker.day(day, include_diff=False, **cutoff)
                        counts = stats["current"]
                        numbers = progress(self.config, day, counts["total"], stats["previous"]["total"])
                        push_content = f"# 论文日报 · {key}\n\n- 今日净增 {numbers['delta']:+,} 等效字\n- 累计 {counts['total']:,} 等效字（中文 {counts['chinese']:,}，英文 {counts['english']:,}）"
                        media_lines = _media_goal_lines(artifact_progress(self.config, day, counts, stats["previous"]))
                        if media_lines:
                            push_content += "\n" + "\n".join(media_lines)
                        if numbers["shortfall"] is not None:
                            push_content += f"\n- 今日距目标还差 {numbers['shortfall']:,} 字"
                    if not (cancelled and cancelled()):
                        push_report(self.config, day, self.model.redact(push_content))
                        database.execute("UPDATE reports SET pushed = 1 WHERE day = ?", (key,))
        return path
