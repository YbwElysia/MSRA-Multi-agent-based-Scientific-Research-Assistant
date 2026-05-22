"""将智能体生成的幻灯片结构导出为 PPTX。"""

from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt

from app.core.config import get_settings


def export_pptx(paper_id: int, title: str, presentation: dict) -> str | None:
    slides = presentation.get("slides") or []
    if not slides and not presentation.get("outline"):
        return None

    prs = Presentation()
    # 标题页
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = title[:80]
    if len(slide.placeholders) > 1:
        slide.placeholders[1].text = "科研文献智能辅助生成系统"

    for s in slides:
        layout = prs.slide_layouts[1]
        sl = prs.slides.add_slide(layout)
        sl.shapes.title.text = (s.get("title") or "要点")[:80]
        body = sl.placeholders[1].text_frame
        body.clear()
        for bullet in s.get("bullets") or []:
            p = body.add_paragraph()
            p.text = str(bullet)[:500]
            p.level = 0
            p.font.size = Pt(18)

    out_dir = get_settings().export_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"paper_{paper_id}_presentation.pptx"
    prs.save(str(path))
    return str(path)
