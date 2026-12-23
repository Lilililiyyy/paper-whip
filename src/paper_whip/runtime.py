import logging
import sqlite3
from contextlib import closing
from datetime import date, datetime, time, timedelta
from threading import Event, Lock, RLock, Thread
from time import monotonic

from .coach import Presentation, feedback, research_rule
from .notifier import toast
from .progress import progress
from .sqlite_db import connect as connect_db
from .supervision import CHECKPOINT_SECONDS, Supervision

log = logging.getLogger(__name__)


class Runtime:
    def __init__(self, config, tracker, activity, reports, model, notify=toast):
        self.config = config
        self.tracker = tracker
        self.activity = activity
        self.reports = reports
        self.model = model
        self.notify = notify
        config.data_dir.mkdir(parents=True, exist_ok=True)
        self.database = config.data_dir / "runtime.sqlite3"
        self._lock = RLock()
        self._foreground_lock = Lock()
        self._foreground_sample_at = None
        self._foreground = None
        self._foreground_observed = None
        self._stop = Event()
        self._activity_wake = Event()
        self._report_wake = Event()
        self._threads = []
        self._lease = None
        self._last_alert = {}
        self._alert_rule = None
        self._last_phrase = ""
        self.presentation = Presentation.load(config.data_dir)
        self._episode_category = "unknown"
        self._episode_start = None
        self._episode_alerts = set()
        self._status = {"activity_available": None, "browser_available": False, "category": "unknown", "last_poll": None, "alert": None}
        self._document_key = config.document_data_dir.name if config.tracked_path else "legacy"
        scope = None if config.single_document_only and config.tracked_path is None else self._document_key
        self.supervision = Supervision(self.database, scope)
        self.reports.supervision = self.supervision
        with closing(connect_db(self.database, wal=True)) as database, database:
            database.execute("CREATE TABLE IF NOT EXISTS alerts (at TEXT NOT NULL, kind TEXT NOT NULL)")
            database.execute(
                """CREATE TABLE IF NOT EXISTS supervision_summaries (
                    document TEXT NOT NULL, day TEXT NOT NULL, requested_at TEXT NOT NULL, state TEXT NOT NULL,
                    PRIMARY KEY (document, day))"""
            )
        self._summaries = self._load_summaries()

    def _now(self):
        return datetime.now(self.config.tz)

    def _load_summaries(self):
        with closing(connect_db(self.database)) as database:
            rows = database.execute(
                "SELECT day, requested_at, state FROM supervision_summaries WHERE document = ?",
                (self._document_key,),
            ).fetchall()
        return {date.fromisoformat(day): (datetime.fromisoformat(requested), state)
                for day, requested, state in rows}

    def status(self):
        with self._lock:
            summary = self._summaries.get(self._now().date())
            return {
                **self._status,
                "presentation": self.presentation.model_dump(),
                "supervision_enabled": self.supervision.enabled,
                "supervision_revision": self.supervision.revision,
                "summary_state": summary[1] if summary else None,
            }

    def change_presentation(self, presentation):
        with self._lock:
            self.presentation = presentation
            self._status["alert"] = None

    def alert_rule(self, alert_id):
        with self._lock:
            alert = self._status["alert"]
            if not alert or alert_id != alert["id"] or not self._alert_rule:
                raise ValueError("提醒已过期，请在设置的活动分类中调整。")
            return self._alert_rule

    def foreground_category(self) -> str | None:
        """Share the lightweight foreground sample across interested sockets."""
        with self._foreground_lock:
            with self._lock:
                if self.supervision.started_at is None:
                    return None
                sampled_at = monotonic()
                if self._foreground_sample_at is not None and sampled_at - self._foreground_sample_at < 0.5:
                    return self._foreground
                observed = self._foreground_observed
                afk = self._status["category"] == "afk"
            self._foreground = self.activity.live_category(self._now(), observed=observed, afk=afk)
            self._foreground_sample_at = sampled_at
            return self._foreground

    def replace_activity(self, activity):
        """Publish updated activity rules without restarting window or Word monitoring."""
        with self._foreground_lock, self._lock:
            category = self._status["category"]
            if all(group.id != category for group in activity.categories):
                self._status["category"] = "unknown"
            self.activity = activity
            self.config = activity.config
            self._foreground_sample_at = None
            self._status["alert"] = None
        self._activity_wake.set()

    def _reset_activity(self):
        self._episode_category = "unknown"
        self._episode_start = None
        self._episode_alerts.clear()
        self._foreground_sample_at = None
        self._foreground_observed = None
        self._status.update(category="unknown", alert=None)

    def _set_supervision(self, enabled, now):
        if self._stop.is_set():
            raise RuntimeError("监督服务正在重启，请稍后重试")
        if enabled and self.supervision.document is None:
            raise ValueError("先选择要追踪的 Word 文档")
        if self.supervision.set_enabled(enabled, now):
            self._reset_activity()
            self._activity_wake.set()

    def set_supervision(self, enabled: bool, now=None):
        with self._foreground_lock, self._lock:
            self._set_supervision(enabled, now or self._now())

    def toggle_supervision(self, now=None):
        with self._foreground_lock, self._lock:
            self._set_supervision(not self.supervision.enabled, now or self._now())

    def _checkpoint(self, now):
        with self._foreground_lock, self._lock:
            if self.supervision.checkpoint(now):
                self._reset_activity()
                self._activity_wake.set()

    @staticmethod
    def _last_run(spans, now):
        if not spans:
            return "unknown", now, now, {}
        current = spans[-1]
        if len(spans) > 1 and current.get("telemetry_gap") == "same-window":
            tail_start = datetime.fromisoformat(current["start"])
            tail_end = datetime.fromisoformat(current["end"])
            if (tail_end - tail_start).total_seconds() <= 6 and spans[-2]["end"] == current["start"]:
                spans = spans[:-1]
                current = spans[-1]
        ending = datetime.fromisoformat(current["end"])
        if current.get("inferred") or (now - ending).total_seconds() > 15:
            return "unknown", now, now, {}
        category = current["category"]
        grace = current.get("reminder_grace_seconds")
        began = datetime.fromisoformat(current["start"])
        for span in reversed(spans[:-1]):
            span_end = datetime.fromisoformat(span["end"])
            if (began - span_end).total_seconds() > 2:
                break
            span_start = datetime.fromisoformat(span["start"])
            if span["category"] != category:
                if span.get("telemetry_gap") == "missing-window" and (began - span_start).total_seconds() <= 2:
                    continue
                break
            if not span.get("inferred") and (
                span.get("reminder_grace_seconds") != grace or (grace and span.get("app") != current.get("app"))
            ):
                break
            began = span_start
        return category, began, ending, current

    @staticmethod
    def _confirmed_seconds(spans, start, end):
        seconds = (end - start).total_seconds()
        for span in spans:
            if span.get("inferred"):
                overlap = min(end, datetime.fromisoformat(span["end"])) - max(start, datetime.fromisoformat(span["start"]))
                seconds -= max(0, overlap.total_seconds())
        return seconds

    def _can_alert(self, key, now):
        prior = self._last_alert.get(key)
        return key not in self._episode_alerts and (prior is None or now - prior >= timedelta(minutes=self.config.cooldown_minutes))

    def poll(self, now=None):
        measured_now = now or self._now()
        with self._lock:
            started = self.supervision.started_at
            if started is None or started >= measured_now:
                return
            revision = self.supervision.revision
            activity = self.activity
            config = self.config
        lookback = max(config.strong_minutes, config.word_reminder_minutes, config.message_grace_minutes) + 10
        query_start = max(started, measured_now - timedelta(minutes=lookback))
        result = activity.get(query_start, measured_now)
        category, began, ending, active = self._last_run(result["spans"], measured_now)
        with self._lock:
            if activity is not self.activity or revision != self.supervision.revision or self._stop.is_set():
                return
            self._foreground_observed = active if not active.get("inferred") and (active.get("domain") or category == "afk") else None
            self._status.update(activity_available=result["available"], browser_available=result["browser_available"], category=category, last_poll=measured_now.isoformat())
            if category != self._episode_category or self._episode_start is None or (began > query_start and began > self._episode_start + timedelta(seconds=2)):
                self._episode_category = category
                self._episode_start = began
                self._episode_alerts.clear()
                self._status["alert"] = None
            if not result["available"]:
                return
            anchor = max(began, started)
            notice = None
            if activity.role(category) == "distraction":
                seconds = self._confirmed_seconds(result["spans"], anchor, ending)
                grace = active.get("reminder_grace_seconds")
                if grace is None or seconds > grace:
                    minutes = seconds / 60
                    if "strong" not in self._episode_alerts and minutes >= config.strong_minutes and self._can_alert("strong", measured_now):
                        notice = "strong"
                    elif "strong" not in self._episode_alerts and minutes >= config.light_minutes and self._can_alert("light", measured_now):
                        notice = "light"
            if category == "writing":
                saved = self.tracker.last_document_snapshot()
                if saved:
                    anchor = max(anchor, datetime.fromisoformat(saved))
                if self._confirmed_seconds(result["spans"], anchor, ending) >= config.word_reminder_minutes * 60 and self._can_alert("word", measured_now):
                    notice = "word"
            if notice is None:
                return

        if notice == "word":
            title = "保存论文"
            body, phrase = feedback(config, notice, {}, previous=self._last_phrase)
        else:
            stats = self.tracker.day(measured_now.date(), include_diff=False)
            info = progress(config, measured_now.date(), stats["current"]["total"], stats["previous"]["total"])
            body, phrase = feedback(config, notice, info, int(minutes), self._last_phrase)
            title = "回到论文" if notice == "light" else "论文写作提醒"
            if notice == "strong" and self.model.enabled and not (self.presentation.privacy or self.presentation.quiet):
                context = {"分心分钟": int(minutes), "今日净增": info["delta"], "今日字数缺口": info["shortfall"], "距截止天数": info["days_to_deadline"]}
                if config.share_activity_titles and active.get("title"):
                    context["窗口标题"] = self.model.redact(active["title"])[:160]
                suggestion = self.model.nudge(context)
                current = self._now() if now is None else measured_now
                if current > measured_now + timedelta(seconds=2):
                    with self._lock:
                        if revision != self.supervision.revision or self._stop.is_set():
                            return
                    recent = activity.get(max(started, measured_now - timedelta(seconds=15)), current)
                    latest_category, _, _, latest = self._last_run(recent["spans"], current)
                    if not recent["available"] or latest_category != category:
                        return
                    if latest.get("reminder_grace_seconds") and latest.get("app") != active.get("app"):
                        return
                if suggestion:
                    body = suggestion
        with self._lock:
            delivered_at = measured_now if now is not None else self._now()
            if activity is not self.activity or revision != self.supervision.revision or self._stop.is_set():
                return
            self._alert_rule = research_rule(config, active) if notice != "word" else None
            self._last_phrase = phrase
            if self.presentation.privacy:
                body = "按 Ctrl+S，保存这段进展。" if notice == "word" else f"已分心 {int(minutes)} 分钟。回来写一句吧。"
            self._status["alert"] = {"can_correct": self._alert_rule is not None, "id": f"{delivered_at.isoformat()}-{notice}", "at": delivered_at.isoformat(),
                                     "severity": notice, "title": title, "message": body}
            if config.toast_enabled and not self.presentation.quiet:
                self.notify(title, body)
            if notice == "strong":
                self._episode_alerts.add("light")
            self._episode_alerts.add(notice)
            self._last_alert[notice] = delivered_at
            with closing(connect_db(self.database)) as database, database:
                database.execute("INSERT INTO alerts VALUES (?, ?)", (delivered_at.isoformat(), notice))

    def request_report(self, now=None):
        if self.supervision.document is None:
            raise ValueError("先选择要追踪的 Word 文档")
        now = (now or self._now()).astimezone(self.config.tz)
        self._checkpoint(now)
        today = now.date()
        with self._lock:
            if self._stop.is_set():
                raise RuntimeError("监督服务正在重启，请稍后重试")
            previous = self._summaries.get(today)
            if previous and previous[1] == "pending":
                return
            with closing(connect_db(self.database)) as database, database:
                database.execute(
                    "INSERT OR REPLACE INTO supervision_summaries VALUES (?, ?, ?, 'pending')",
                    (self._document_key, today.isoformat(), now.isoformat()),
                )
            self._summaries[today] = (now, "pending")
        self._report_wake.set()

    def _pending_summary(self, now):
        with self._lock:
            pending = (requested for day, (requested, state) in self._summaries.items()
                       if state == "pending" and day <= now.date())
            return min(pending, default=None)

    def _generate_summary(self, requested):
        day = requested.date()
        result = "ready"
        try:
            if day == self._now().date():
                self.tracker.scan()
            if self._stop.is_set():
                return
            self.reports.generate(day, now=requested, force=True, cancelled=self._stop.is_set)
        except Exception:
            log.exception("总结今日失败")
            result = "error"
        with self._lock:
            if self._stop.is_set() or self._summaries.get(day) != (requested, "pending"):
                return
            with closing(connect_db(self.database)) as database, database:
                database.execute(
                    "UPDATE supervision_summaries SET state = ? WHERE document = ? AND day = ? AND requested_at = ?",
                    (result, self._document_key, day.isoformat(), requested.isoformat()),
                )
            self._summaries[day] = (requested, result)

    def _run_supervision(self):
        while not self._stop.wait(CHECKPOINT_SECONDS):
            try:
                self._checkpoint(self._now())
            except Exception:
                log.exception("记录监督时间失败，下次检查重试")

    def _run_activity(self):
        next_scan = monotonic() + 180
        while not self._stop.is_set():
            self._activity_wake.clear()
            try:
                if monotonic() >= next_scan:
                    next_scan = monotonic() + 180
                    self.tracker.scan()
                self.poll()
            except Exception:
                log.exception("活动检查失败，下次轮询重试")
            until_scan = max(0, next_scan - monotonic())
            delay = min(until_scan, self.config.poll_seconds) if self.supervision.enabled else until_scan
            self._activity_wake.wait(delay)

    def _run_reports(self):
        next_automatic = 0.0
        checked_day = None
        while not self._stop.is_set():
            self._report_wake.clear()
            now = self._now()
            if self.supervision.document is None:
                self._report_wake.wait(30)
                continue
            if requested := self._pending_summary(now):
                self._generate_summary(requested)
                if self._stop.is_set():
                    break
            now = self._now()
            if checked_day != now.date() or monotonic() >= next_automatic:
                checked_day = now.date()
                try:
                    self._checkpoint(now)
                    failed = False
                    for day in self.reports.due(now):
                        if self._stop.is_set():
                            break
                        try:
                            self.reports.generate(day, now=now, push=bool(self.config.webhook_kind and self.config.webhook_url),
                                                  cancelled=self._stop.is_set)
                        except Exception:
                            log.exception("%s 日报归档或推送失败", day)
                            failed = True
                    next_automatic = monotonic() + (120 if failed else 30)
                except Exception:
                    log.exception("定时复盘或推送失败")
                    next_automatic = monotonic() + 120
            now = self._now()
            if self._stop.is_set():
                break
            if checked_day == now.date() and self._pending_summary(now) is None:
                midnight = datetime.combine(now.date() + timedelta(days=1), time.min, now.tzinfo)
                until_midnight = max(0, midnight.timestamp() - now.timestamp())
                self._report_wake.wait(min(until_midnight, max(0, next_automatic - monotonic())))

    def start(self):
        self._lease = sqlite3.connect(self.config.data_dir / "service.sqlite3", timeout=0.1, check_same_thread=False)
        try:
            self._lease.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            self._lease.close()
            self._lease = None
            raise RuntimeError("当前配置的后台服务已经启动") from error
        try:
            self.tracker.start()
            with self._lock:
                self._summaries = self._load_summaries()
                self.supervision.resume(self._now())
            self._threads = [Thread(target=callback, daemon=True)
                             for callback in (self._run_supervision, self._run_activity, self._run_reports)]
            for thread in self._threads:
                thread.start()
        except BaseException:
            self.stop()
            raise

    def stop(self):
        with self._foreground_lock, self._lock:
            self._stop.set()
            try:
                self.supervision.finish(self._now())
            except sqlite3.Error:
                log.exception("结束监督时间段失败，将在下次启动时恢复")
        self._activity_wake.set()
        self._report_wake.set()
        for thread in self._threads:
            if thread.ident is not None:
                thread.join(timeout=5)
        try:
            self.tracker.stop()
        finally:
            if self._lease is not None:
                self._lease.close()
                self._lease = None
