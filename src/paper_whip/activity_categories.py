"""Configurable application groups and their stable identifiers."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from .activity_rules import ACTIVITY_ID_PATTERN, LEGACY_CATEGORY_IDS, app_key, domain_key


class ActivityCategory(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    id: str = Field(pattern=ACTIVITY_ID_PATTERN)
    name: str = Field(min_length=1, max_length=24)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    role: Literal["writing", "work", "neutral", "distraction"]
    apps: tuple[str, ...] = Field(default=(), max_length=250)
    title_keywords: tuple[str, ...] = Field(default=(), max_length=100)
    domains: tuple[str, ...] = Field(default=(), max_length=100)

    @field_validator("apps", "title_keywords", "domains")
    @classmethod
    def normalize_matches(cls, values: tuple[str, ...], info) -> tuple[str, ...]:
        normalize = {"apps": app_key, "title_keywords": str.casefold, "domains": domain_key}[info.field_name]
        matched = {}
        for value in values:
            key = normalize(value)
            if not key or len(value) > 400:
                raise ValueError("请填写有效的软件名、标题关键词或网站域名")
            display = key if info.field_name == "domains" else value
            matched.setdefault(key, display)
        return tuple(matched.values())

    @model_validator(mode="after")
    def protect_writing(self):
        if (self.id == "writing") != (self.role == "writing"):
            raise ValueError("写作角色仅用于正在跟踪的 Word 稿件")
        if self.id == "writing" and (self.apps or self.title_keywords or self.domains):
            raise ValueError("写作分类自动识别当前稿件")
        return self

    def as_dict(self) -> dict:
        return self.model_dump(mode="json")


def category_id(value: str) -> str:
    return LEGACY_CATEGORY_IDS.get(value, value)


BROWSER_APPS = {
    "chrome": {"chrome", "google chrome", "chromium", "ungoogled-chromium"},
    "edge": {"msedge", "microsoft edge", "edge"},
    "firefox": {"firefox", "firefox-esr", "librewolf", "waterfox"},
    "brave": {"brave", "brave browser"},
    "opera": {"opera", "opera gx"},
    "vivaldi": {"vivaldi"},
    "arc": {"arc"},
    "dia": {"dia"},
    "safari": {"safari"},
    "quark": {"quark", "quark browser", "quarkbrowser", "夸克"},
}
MESSAGE_APPS = ("wechat", "weixin", "wechatappex", "wechatapp", "wechatapphost",
                "weixinappex", "qq", "qqnt", "tim", "微信", "腾讯QQ")


DEFAULT_CATEGORIES = (
    ActivityCategory(id="writing", name="写作", color="#52c590", role="writing"),
    ActivityCategory(id="office", name="办公", color="#5ba6e7", role="work", apps=(
        "winword", "word", "wps", "wps office", "wpspdf", "wpscloudsvr", "ksoqing", "et", "wpp",
        "excel", "powerpnt", "powerpoint", "visio", "onenote", "outlook", "origin", "origin64",
        "originpro", "originlab", "foxitpdfeditor", "foxitphantompdf", "foxitpdfreader", "foxitreader",
        "cajviewer", "acrord32", "acrobat", "sumatrapdf", "zotero", "endnote", "obisidian", "obsidian",
        "marktext", "typora", "notion", "xmind", "draw.io", "mathtype", "mathpix", "mathpix snip",
        "ludashiocr", "youdaodict", "deepl", "pot", "pixpin", "snipaste", "snippingtool",
        "notepad", "notepad++", "feishu", "lark", "wemeetapp", "tencentdocs", "腾讯会议",
        "paper-whip-desktop", "aw-qt", "aw-server", "explorer", "searchapp", "searchhost", "searchui",
        "shellexperiencehost", "startmenuexperiencehost", "systemsettings", "openwith", "taskmgr",
        "clash party", "clash verge", "clash for windows", "msrdc", "稻壳阅读器", "docear",
    )),
    ActivityCategory(id="transmission", name="传动设计", color="#47b9b5", role="work", apps=(
        "kisssoft", "kisssys", "masta", "smartmasta", "romax", "romaxdesigner", "romax concept",
        "romax enduro", "etagear", "zsgear", "geartrax", "精益传动", "abaqus", "abaqus cae",
        "abqcae", "abqcae-k", "abqcae-g", "fe-safe", "isight", "tosca", "solidworks", "sldworks",
        "creo", "parametric", "caxa", "caxacad", "zwcad", "freecad", "keyshot", "matlab", "gwyddion",
        "ansys", "ansyswbu", "workbench",
    )),
    ActivityCategory(id="development", name="AI与编程", color="#9b83df", role="work", apps=(
        "cursor", "t3 code", "t3 code (beta)", "antigravity", "codex", "trae", "windsurf", "kiro",
        "claude", "claude code", "code", "code - insiders", "vscode", "devenv", "visual studio",
        "pycharm", "pycharm64", "qtcreator", "qt creator", "spyder", "zed", "jupyter",
        "warp", "windterm", "windows terminal", "windowsterminal", "powershell", "pwsh", "cmd",
        "docker", "docker desktop", "navicat", "navicatpremium", "chatgpt", "doubao", "豆包",
        "cherry studio", "cherrystudio", "chatbox", "chatgear", "ima", "ima copilot", "mineru",
        "aipy pro", "deepseek",
    )),
    ActivityCategory(id="browser", name="浏览器", color="#d3a65e", role="neutral",
                     apps=tuple(sorted(app for apps in BROWSER_APPS.values() for app in apps))),
    ActivityCategory(id="slacking", name="摸鱼", color="#ed768a", role="distraction", apps=(
        *MESSAGE_APPS, "steam", "steamwebhelper", "wegame", "leagueclient", "leagueclientux", "league of legends",
        "riotclientservices", "riotclientux", "crossfire", "cf", "gamebar", "douyin",
        "抖音", "iqiyi", "爱奇艺", "qqlive", "腾讯视频", "douyu", "斗鱼", "网飞猫",
        "cloudmusic", "网易云音乐", "qqmusic", "potplayer", "potplayermini64", "potplayermini", "微信小程序",
    )),
)
SYSTEM_CATEGORIES = (
    ActivityCategory(id="afk", name="离开", color="#778394", role="neutral"),
    ActivityCategory(id="unknown", name="其他", color="#a7afba", role="neutral"),
)
_CATEGORY_LIST = TypeAdapter(tuple[ActivityCategory, ...])


def parse_categories(raw) -> tuple[ActivityCategory, ...]:
    categories = _CATEGORY_LIST.validate_python(raw)
    identifiers = {category.id for category in categories}
    if len(categories) > 40 or len(identifiers) != len(categories):
        raise ValueError("分类 ID 必须唯一，至多保存 40 个分类")
    if not {"writing", "slacking"} <= identifiers:
        raise ValueError("写作和摸鱼分类必须保留")
    if identifiers.intersection((*LEGACY_CATEGORY_IDS, *(category.id for category in SYSTEM_CATEGORIES))):
        raise ValueError("请选择新的分类 ID")
    for field, normalize in (("apps", app_key), ("title_keywords", str.casefold), ("domains", str.casefold)):
        rules = [normalize(value) for category in categories for value in getattr(category, field)]
        if len(rules) != len(set(rules)):
            raise ValueError("一个软件、标题关键词或网站域名只能归到一个分类")
    return categories


# Keep the original identifiers and defaults for configurations written before the wizard.
ACADEMIC_PRESETS = {
    "general": ("通用学术", "Zotero、NoteExpress、知网、PDF 阅读器、RStudio"),
    "engineering": ("理工科 / 机械与仿真", "MATLAB、Origin、SolidWorks、Abaqus、ANSYS、KISSsoft"),
    "computing": ("计算机 / AI", "VS Code、Cursor、PyCharm、Jupyter、终端"),
    "humanities": ("文社科 / 经管法", "SPSS、Stata、EViews、NVivo、北大法宝"),
    "medicine": ("医学 / 生物", "GraphPad Prism、ImageJ、PyMOL、SPSS、EndNote"),
}


def academic_categories(preset: str) -> tuple[ActivityCategory, ...]:
    """Build a validated set of rules for a fresh desktop profile."""
    if preset not in ACADEMIC_PRESETS:
        raise ValueError("请选择已有的学科模板。")
    original = {group.id: group for group in DEFAULT_CATEGORIES}
    office = original["office"]
    origins = ("origin", "origin64", "originpro", "originlab")
    office_apps = tuple(app for app in office.apps if app not in origins)
    groups = [
        original["writing"],
        ActivityCategory(id="office", name="文献与办公", role="work", color=office.color,
                         apps=(*office_apps, "noteexpress"),
                         title_keywords=("中国知网", "万方数据", "Google Scholar", "谷歌学术"),
                         domains=("cnki.net", "wanfangdata.com.cn", "scholar.google.com", "pubmed.ncbi.nlm.nih.gov")),
        ActivityCategory(id="analysis", name="数据分析与科研工具", role="work", color="#47b9b5",
                         apps=(*origins, "rstudio", "rgui", "rterm", "jamovi", "jasp", "minitab")),
    ]
    if preset == "engineering":
        groups.append(original["transmission"].model_copy(update={"name": "工程与仿真", "color": "#607dd3"}))
    elif preset == "computing":
        groups.append(original["development"])
    elif preset == "humanities":
        groups.append(ActivityCategory(
            id="humanities", name="社科与经管法", role="work", color="#a776c2",
            apps=("spss", "stats", "stata", "stata-64", "statase-64", "statamp-64", "eviews", "eviews13",
                  "eviews14", "nvivo", "maxqda"), title_keywords=("北大法宝", "威科先行", "中国裁判文书网"),
            domains=("pkulaw.com", "wkinfo.com.cn", "wenshu.court.gov.cn"),
        ))
    elif preset == "medicine":
        groups.append(ActivityCategory(
            id="medicine", name="医学与生物", role="work", color="#607dd3",
            apps=("prism", "graphpad prism", "imagej", "imagej-win64", "fiji", "pymol", "spss", "stats",
                  "snapgene", "flowjo", "qupath"),
        ))
    groups.extend([original["browser"], original["slacking"]])
    return parse_categories(groups)
