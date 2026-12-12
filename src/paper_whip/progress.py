from datetime import date
from math import ceil
from statistics import mean

from .config import Settings


def progress(config: Settings, day: date, current: int, previous: int) -> dict:
    target = config.target_words
    deadline = config.deadline
    days = (deadline - day).days if deadline else None
    remaining_at_start = max(0, target - previous) if target else None
    remaining_now = max(0, target - current) if target else None
    daily_goal = None
    next_daily_goal = None
    if days is not None and remaining_at_start is not None:
        daily_goal = ceil(remaining_at_start / (days + 1)) if days >= 0 else None
        next_daily_goal = ceil(remaining_now / days) if days > 0 else None
    delta = current - previous
    return {
        "target": target,
        "deadline": deadline.isoformat() if deadline else None,
        "current": current,
        "previous": previous,
        "delta": delta,
        "completion": min(current / target, 1.0) if target else None,
        "days_to_deadline": days,
        "daily_goal": daily_goal,
        "shortfall": max(0, daily_goal - delta) if daily_goal is not None else None,
        "next_daily_goal": next_daily_goal,
    }


def artifact_progress(config: Settings, day: date, current: dict, previous: dict) -> dict:
    days = (config.deadline - day).days if config.deadline else None
    metrics = {}
    for name, field, target in (
        ("words", "total", config.target_words or 0),
        ("images", "images", config.target_images),
        ("tables", "tables", config.target_tables),
    ):
        count = current.get(field, 0)
        before = previous.get(field, 0)
        delta = count - before
        today = daily_goal = None
        overall = min(count / target, 1.0) if target else None
        if target and days is not None and days >= 0:
            remaining = max(target - before, 0)
            if not remaining and count < target:
                # A deletion can reopen a previously completed target.
                remaining = target - count
            daily_goal = remaining / (days + 1)
            if name == "words":
                daily_goal = ceil(daily_goal)
            if daily_goal:
                today = min(max(delta / daily_goal, 0.0), 1.0)
        metrics[name] = dict(target=target, current=count, previous=before, delta=delta,
                             daily_goal=daily_goal, today=today, overall=overall)

    today_parts = [metric["today"] for metric in metrics.values() if metric["today"] is not None]
    overall_parts = [metric["overall"] for metric in metrics.values() if metric["overall"] is not None]
    today = mean(today_parts) if today_parts else None
    if today is None and days is not None and days >= 0 and overall_parts and all(value == 1 for value in overall_parts):
        today = 1.0
    return dict(today=today, overall=mean(overall_parts) if overall_parts else None, metrics=metrics)
