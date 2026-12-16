"""Local writing feedback. Only built-in lines may appear in a public card."""

from pathlib import Path
from random import choice
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from .activity import BROWSER_FAMILY, _suggested_rule
from .activity_rules import ActivityRule, app_key, domain_key

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\r\n]+$")]
Lines = Annotated[list[Line], Field(max_length=40)]


class Presentation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    privacy: bool = False
    quiet: bool = False
    sound: Literal["off", "tap", "chime"] = "off"

    @classmethod
    def load(cls, folder: Path):
        try:
            return cls.model_validate_json((folder / "presentation.json").read_bytes())
        except FileNotFoundError:
            return cls()
        except (OSError, ValidationError):
            return cls(privacy=True, quiet=True)


class Phrases(BaseModel):
    model_config = ConfigDict(extra="forbid")
    light: Lines = Field(default_factory=list)
    strong: Lines = Field(default_factory=list)
    word: Lines = Field(default_factory=list)
    progress: Lines = Field(default_factory=list)
    rest: Lines = Field(default_factory=list)
    sprint: Lines = Field(default_factory=list)


BUILTIN = {
    "严厉导师": Phrases(
        light=["回到稿件，写清下一段的论点。", "先把手头的论据落到纸上。"],
        strong=["现在关掉无关页面，写三句再休息。", "给下一段定个小标题，马上动笔。"],
        word=["保存一下。每一处修改都要留底。", "按 Ctrl+S，再核对一次图表编号。"],
        progress=["进度已记下。明天先核对证据与结论。", "有推进。再读一遍段落之间的过渡。"],
        rest=["下次先写一个能验证的论点。", "先列三条证据，再写正文。"],
        sprint=["本轮完成，检查引用后休息。", "按计划收笔。给下一轮留一句提纲。"]),
    "毒舌督工": Phrases(
        light=["鼠标很忙，光标在等你。", "这段冲浪能写进研究方法吗？"],
        strong=["参考文献还没齐，浏览记录先满了。", "给论文也分一点屏幕时间吧。"],
        word=["别让灵感只住在内存里，按 Ctrl+S。", "快存档，别给重写留机会。"],
        progress=["键盘今天拿到了出场费。", "今天的光标，总算没白闪。"],
        rest=["论文暂时不会自传，先替它写一句。", "让空白页先输一行。"],
        sprint=["本轮交卷，允许键盘带薪休息。", "这一轮，光标跑赢了进度条。"]),
    "温和鼓励": Phrases(
        light=["慢慢回来，先接着上一句写。", "准备好了吗？先写一行就好。"],
        strong=["伸个懒腰，回来补上一个小例子。", "把下一步拆小一点，从一句话开始。"],
        word=["记得按 Ctrl+S，把这段努力收好。", "先保存，喝口水再继续。"],
        progress=["这一点点积累，也值得好好庆祝。", "又往前走了一段，今天辛苦了。"],
        rest=["整理思路也需要时间，下次从一句话开始。", "从最有把握的一小段开始就好。"],
        sprint=["给刚才专注的自己一点掌声。", "这一轮辛苦了，起来走一走吧。"]),
}


def read_phrases(data_dir: Path) -> Phrases:
    try:
        return Phrases.model_validate_json((data_dir / "phrases.json").read_bytes())
    except (OSError, ValidationError):
        return Phrases()


def line(config, event: str, previous: str = "", *, public=False) -> str:
    custom = [] if public else getattr(read_phrases(config.data_dir), event)
    options = custom or getattr(BUILTIN[config.persona], event)
    return choice([option for option in options if option != previous] or options)


def feedback(config, event: str, info: dict, minutes=0, previous="") -> tuple[str, str]:
    phrase = line(config, event, previous)
    detail = ""
    if event in {"light", "strong"}:
        detail = f"已连续分心 {minutes} 分钟。"
    elif event in {"progress", "rest"}:
        detail = f"今日净增 {info['delta']:+,} 字。"
    gap = info.get("shortfall")
    days = info.get("days_to_deadline")
    if event != "word":
        if gap:
            detail += f"今日还差 {gap:,} 字。"
        if days is not None and 0 <= days <= 7:
            detail += f"距截止还有 {days} 天。" if days else "今天截止。"
    return detail + phrase, phrase


def research_rule(config, active: dict) -> ActivityRule | None:
    """Match the activity that caused the alert, never the bubble or an entire browser."""
    if active.get("inferred"):
        return None
    work = next((item.id for item in config.activity_categories if item.role == "work"), None)
    if not work:
        return None
    app, title = active.get("app", ""), active.get("title", "")
    host = domain_key(active.get("domain") or "")
    target = _suggested_rule(app, title, host)
    if not target:
        if host:
            target = {"kind": "domain", "value": host}
        elif app_key(app) and app_key(app) not in BROWSER_FAMILY:
            target = {"kind": "app", "value": app_key(app)}
        else:
            return None
    try:
        return ActivityRule(category=work, **target)
    except ValidationError:
        return None
