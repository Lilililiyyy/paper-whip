from datetime import date

import pytest

from paper_whip.config import Settings
from paper_whip.progress import artifact_progress


DAY = date(2031, 4, 28)


def test_daily_progress_uses_remaining_targets_and_fractional_media_quotas(tmp_path):
    config = Settings(paper_dir=tmp_path, target_words=100, target_images=4, target_tables=2,
                      deadline=date(2031, 5, 1))
    previous = {"total": 60, "images": 1, "tables": 2}
    current = {"total": 65, "images": 2, "tables": 2}
    result = artifact_progress(config, DAY, current, previous)

    assert result["today"] == 0.75
    assert result["overall"] == pytest.approx((0.65 + 0.5 + 1) / 3)
    assert result["metrics"]["words"]["daily_goal"] == 10
    assert result["metrics"]["images"] == {
        "target": 4, "current": 2, "previous": 1, "delta": 1, "daily_goal": 0.75,
        "today": 1, "overall": 0.5,
    }
    assert result["metrics"]["tables"]["daily_goal"] == 0
    assert result["metrics"]["tables"]["today"] is None


def test_daily_progress_handles_reopened_targets_overdue_goals_and_no_goals(tmp_path):
    config = Settings(paper_dir=tmp_path, target_images=2, deadline=DAY)
    done = {"images": 2}
    reopened = {"images": 1, "tables": 12}
    assert artifact_progress(config, DAY, done, done)["today"] == 1
    result = artifact_progress(config, DAY, reopened, done)
    assert result["today"] == 0 and result["overall"] == 0.5
    assert result["metrics"]["images"]["delta"] == -1
    assert result["metrics"]["tables"]["delta"] == 12
    assert result["metrics"]["tables"]["overall"] is None

    overdue = artifact_progress(config, date(2031, 4, 29), reopened, done)
    assert overdue["today"] is None and overdue["overall"] == 0.5
    no_goals = artifact_progress(Settings(paper_dir=tmp_path), DAY, reopened, done)
    assert no_goals["today"] is None and no_goals["overall"] is None
