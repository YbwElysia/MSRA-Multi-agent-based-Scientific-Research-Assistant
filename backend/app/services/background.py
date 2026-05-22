"""后台任务 — 替代 Celery，供桌面版 FastAPI BackgroundTasks 使用。"""

from app.core.database import async_session
from app.models.entities import Paper
from app.services.pdf_parser import parse_pdf_to_markdown
from app.services.rag import get_paper_rag


async def parse_paper_pdf_task(paper_id: int) -> None:
    async with async_session() as db:
        paper = await db.get(Paper, paper_id)
        if not paper or not paper.file_path:
            return
        try:
            md = parse_pdf_to_markdown(paper.file_path)
            paper.parsed_markdown = md
            paper.parse_status = "completed"
            await db.commit()
            try:
                get_paper_rag().index_paper(paper.id, md)
            except Exception:
                pass
        except Exception:
            paper.parse_status = "failed"
            await db.commit()
