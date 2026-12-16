"""Local first-run setup. The wizard never changes the supplied Word document."""

import os
import tempfile
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .activity_categories import ACADEMIC_PRESETS
from .desktop_startup import PROJECT
from .outline import MAX_OUTLINE_UPLOAD, extract_outline
from .planner import Chapter, OutlineChapter, PaperPlan


SAMPLE = PROJECT / "docs" / "example" / "paper-whip-demo.docx"


class OnboardingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: int = Field(ge=0, strict=True)
    paper_file: str | None = Field(default=None, min_length=1)
    demo: bool = Field(default=False, strict=True)
    preset: str = "general"
    persona: str = "温和鼓励"
    target_words: int = Field(gt=0, le=2_000_000, strict=True)
    deadline: date
    import_outline: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_choices(self):
        if self.demo == bool(self.paper_file):
            raise ValueError("请选择一份 Word / WPS 稿件或使用示例稿。")
        if self.preset not in ACADEMIC_PRESETS:
            raise ValueError("请选择已有的学科模板。")
        return self


def documents_directory() -> Path:
    if os.name == "nt":
        import ctypes

        # CSIDL_PERSONAL also resolves the redirected Documents folder.
        path = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, path) == 0 and path.value:
            return Path(path.value)
    return Path.home() / "Documents"


@contextmanager
def manuscript_source(payload: OnboardingRequest):
    if not payload.demo:
        yield payload.paper_file
        return

    try:
        data = SAMPLE.read_bytes()
    except OSError:
        raise ValueError("未找到随包示例稿。请检查安装目录，或选择自己的 .docx 稿件。") from None
    folder = documents_directory() / "论文小皮鞭"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix="paper-whip-demo-", suffix=".docx", delete=False) as copy:
            path = Path(copy.name)
            copy.write(data)
    except OSError:
        raise ValueError("无法创建示例副本。请检查文档文件夹的写入权限。") from None
    try:
        yield path
    except Exception:
        # A failed save must not delete an edited file.
        if unchanged_demo(path):
            path.unlink(missing_ok=True)
        raise


def unchanged_demo(path: Path) -> bool:
    try:
        return (not path.is_symlink() and path.is_file() and path.stat().st_size == SAMPLE.stat().st_size
                and path.read_bytes() == SAMPLE.read_bytes())
    except OSError:
        return False


def initial_plan(path: Path, payload: OnboardingRequest) -> tuple[PaperPlan, list[str]]:
    warnings = []
    chapters = [OutlineChapter(title="全文")]
    if payload.import_outline:
        try:
            with path.open("rb") as handle:
                outline = extract_outline(handle.read(MAX_OUTLINE_UPLOAD + 1))
            if len(outline.chapters) > payload.target_words:
                raise ValueError("目标字数少于章节数。")
            chapters = outline.chapters
            warnings.extend(outline.warnings)
        except ValueError as error:
            warnings.append(f"{error} 已先按全文建立目标。")

    def share(total: int, index: int) -> int:
        return total // len(chapters) + int(index < total % len(chapters))

    media = 6 if payload.demo else 0
    plan = PaperPlan(
        topic="公园可达性分析" if payload.demo else "我的论文", paper_type="毕业论文",
        target_words=payload.target_words, deadline=payload.deadline, target_images=media, target_tables=media,
        chapters=[Chapter(**chapter.model_dump(), deadline=payload.deadline,
                          target_words=share(payload.target_words, index),
                          target_images=share(media, index), target_tables=share(media, index))
                  for index, chapter in enumerate(chapters)],
    )
    return plan, warnings
