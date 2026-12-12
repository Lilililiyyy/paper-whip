"""Extract local chapter titles and tasks from a Word outline."""

import re
import unicodedata
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from pydantic import BaseModel

from .docx_tracker import (
    PARAGRAPH,
    _body_blocks,
    _heading_level,
    _is_toc_paragraph,
    _text,
    _visible_nodes,
)
from .planner import ChapterTask, OutlineChapter


MAX_OUTLINE_UPLOAD = 20 * 1024 * 1024
MAX_OUTLINE_EXPANDED = 96 * 1024 * 1024
MANUAL_HEADING = re.compile(
    r"^(?:第\s*[零〇一二三四五六七八九十百\d]+\s*[章节篇]\s*|"
    r"[一二三四五六七八九十百]+\s*[、.:]\s*|"
    r"(?P<ordinal>[1-9]\d?(?:\.\d{1,2})*)(?:\s*[.、:)]\s*|\s+|(?<=[.\d])(?=[\u3400-\u9fff])))"
)
LIST_STYLE = re.compile(r"(?:List (?:Number|Bullet)|列表 (?:编号|项目符号))\s*([2-9])?", re.IGNORECASE)
OUTLINE_LABELS = {"目录", "大纲", "contents", "table of contents", "outline"}


class OutlinePreview(BaseModel):
    chapters: list[OutlineChapter]
    warnings: list[str]


def _open_word(data: bytes):
    if len(data) > MAX_OUTLINE_UPLOAD:
        raise ValueError("Word 大纲文件最大支持 20 MB。")
    stream = BytesIO(data)
    try:
        with ZipFile(stream) as package:
            entries = package.infolist()
    except BadZipFile:
        raise ValueError("无法读取 Word 大纲。请选择可以在 Word 中打开的 .docx 文件。") from None
    if len(entries) > 4096 or sum(entry.file_size for entry in entries) > MAX_OUTLINE_EXPANDED:
        raise ValueError("Word 大纲解包后体积过大。可以另存一份只包含大纲的 Word 文件。")
    if any(entry.flag_bits & 1 for entry in entries):
        raise ValueError("请在 Word 中将加密大纲另存为可读取的 .docx 文件。")
    stream.seek(0)
    try:
        return Document(stream)
    except (BadZipFile, PackageNotFoundError, XMLSyntaxError, KeyError, RuntimeError, TypeError, ValueError):
        raise ValueError("无法读取 Word 大纲。请选择可以在 Word 中打开的 .docx 文件。") from None


def _level(document, block, title: str) -> int | None:
    if (level := _heading_level(document, block, title)) is not None:
        return min(level, 9)
    style = Paragraph(block, document).style
    visited = set()
    while style is not None and style.style_id not in visited:
        visited.add(style.style_id)
        value = style.element.find(f"./{qn('w:pPr')}/{qn('w:outlineLvl')}")
        rank = value.get(qn("w:val"), "") if value is not None else ""
        if len(rank) == 1 and rank in "012345678":
            return int(rank) + 1
        style = style.base_style

    if len(title) >= 120 or title[-1] in ".。!?！？；;":
        return None
    normalized = unicodedata.normalize("NFKC", title)
    marker = MANUAL_HEADING.match(normalized)
    if marker and normalized[marker.end():].strip():
        ordinal = marker["ordinal"] or ""
        if normalized[marker.end() - 1].isdigit() and "." not in ordinal:
            # Treat a number touching Chinese prose as a heading only for dotted subsection numbers.
            return None
        return min(ordinal.count(".") + 1, 9)
    return None


def _list_level(paragraph: Paragraph) -> int | None:
    ppr = paragraph._p.pPr
    numbering = ppr.numPr if ppr is not None else None
    number_id = numbering.numId.val if numbering is not None and numbering.numId is not None else None
    if number_id == 0:
        return None
    if numbering is not None and numbering.ilvl is not None:
        return min(max(numbering.ilvl.val + 1, 1), 9)
    style = paragraph.style
    match = LIST_STYLE.fullmatch(style.name or "") if style is not None else None
    if match:
        return int(match[1] or 1)
    if number_id is not None and number_id > 0:
        return 1
    return None


def extract_outline(data: bytes) -> OutlinePreview:
    document = _open_word(data)
    items = []
    warnings = []
    for block in _body_blocks(document.element.body):
        if block.tag != PARAGRAPH or _is_toc_paragraph(block):
            continue
        title = " ".join(_text(_visible_nodes(block)).split())
        if not title or title.casefold() in OUTLINE_LABELS:
            continue
        if (level := _level(document, block, title)) is not None:
            items.append((title, level, True))
        elif (level := _list_level(Paragraph(block, document))) is not None:
            items.append((title, level, False))
    base = min((level for _, level, heading in items if heading), default=None)
    included = [(title, level, heading) for title, level, heading in items
                if heading or base is None or level > base]
    if not included:
        raise ValueError("没有识别到大纲标题。请在 Word 中使用标题样式、分级编号或列表。")
    if any(not heading for _, _, heading in included):
        warnings.append("已按 Word 列表层级提取大纲。请在预览里确认章节顺序。")
    base = min(level for _, level, _ in included)
    if base > 1:
        warnings.append(f"文档从第 {base} 级标题开始，已将该级视作一级章节。")
    chapters: list[OutlineChapter] = []
    title_trimmed = False
    for raw_title, level, _ in included:
        title = raw_title[:180].rstrip()
        title_trimmed |= title != raw_title
        if level == base:
            alias = MANUAL_HEADING.sub("", unicodedata.normalize("NFKC", title), count=1).strip()
            chapters.append(OutlineChapter(title=title, match_terms=[alias] if alias and alias != title else []))
            if len(chapters) > 30:
                raise ValueError("当前写作计划最多支持 30 个一级章节。请在 Word 中把相关栏目合并。")
        else:
            if not chapters:
                chapters.append(OutlineChapter(title="待归类任务"))
                warnings.append("第一个一级标题之前有下级标题，已放到「待归类任务」。")
            if len(chapters[-1].tasks) >= 200:
                raise ValueError("单个章节最多支持 200 项任务。请将较长的章节拆分后导入。")
            chapters[-1].tasks.append(ChapterTask(title=title, level=level - base + 1))
    if title_trimmed:
        warnings.append("部分标题超过 180 个字符，已截短。可以在预览中修改。")
    return OutlinePreview(chapters=chapters, warnings=warnings)
