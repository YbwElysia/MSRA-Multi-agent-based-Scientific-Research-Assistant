import shutil
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.paths import get_data_dir
from app.models.entities import AgentTask, AgentTrace, Artifact, Paper, PaperSource
from app.schemas.common import (
    MessageResponse,
    PaperCategoryUpdate,
    PaperDetail,
    PaperNotesUpdate,
    PaperOut,
    PaperTitleUpdate,
)
from app.services.arxiv_service import fetch_arxiv_papers
from app.services.background import parse_paper_pdf_task
from app.services.task_cancellation import cancel_pipeline_for_paper

router = APIRouter()


@router.get("", response_model=list[PaperOut])
async def list_papers(db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(Paper).order_by(Paper.created_at.desc()).limit(100))
    return list(r.scalars().all())


@router.get("/{paper_id}", response_model=PaperDetail)
async def get_paper(paper_id: int, db: AsyncSession = Depends(get_db)):
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")
    return paper


@router.get("/{paper_id}/source")
async def get_paper_source(paper_id: int, db: AsyncSession = Depends(get_db)):
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")
    if paper.source != PaperSource.upload or not paper.file_path:
        raise HTTPException(404, "暂无可查看的上传源文件")

    path = Path(paper.file_path)
    if not path.exists() or not path.is_file():
        raise HTTPException(404, "源文件不存在")
    if path.suffix.lower() != ".pdf":
        raise HTTPException(400, "仅支持查看 PDF 源文件")

    encoded_name = quote(path.name)
    return FileResponse(
        path,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}"},
    )


@router.patch("/{paper_id}/category", response_model=PaperOut)
async def update_paper_category(
    paper_id: int,
    body: PaperCategoryUpdate,
    db: AsyncSession = Depends(get_db),
):
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")
    paper.category = body.category.strip() or "未分类"
    await db.commit()
    await db.refresh(paper)
    return paper


@router.patch("/{paper_id}/title", response_model=PaperOut)
async def update_paper_title(
    paper_id: int,
    body: PaperTitleUpdate,
    db: AsyncSession = Depends(get_db),
):
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "标题不能为空")
    paper.title = title
    await db.commit()
    await db.refresh(paper)
    return paper


@router.patch("/{paper_id}/notes", response_model=PaperDetail)
async def update_paper_notes(
    paper_id: int,
    body: PaperNotesUpdate,
    db: AsyncSession = Depends(get_db),
):
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")
    paper.user_notes = body.user_notes
    await db.commit()
    await db.refresh(paper)
    return paper


@router.post("/upload", response_model=MessageResponse)
async def upload_paper(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "仅支持 PDF")
    settings = get_settings()
    dest = settings.upload_dir / file.filename
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    from app.services.pdf_parser import extract_metadata

    meta = extract_metadata(dest)
    paper = Paper(
        title=meta.get("title") or file.filename,
        authors=meta.get("author"),
        source=PaperSource.upload,
        category="未分类",
        file_path=str(dest),
        parse_status="processing",
    )
    db.add(paper)
    await db.commit()
    await db.refresh(paper)
    background_tasks.add_task(parse_paper_pdf_task, paper.id)
    return MessageResponse(message="上传成功，正在解析 PDF 并建立索引", data={"paper_id": paper.id})


@router.post("/from-arxiv", response_model=MessageResponse)
async def import_from_arxiv(arxiv_id: str, db: AsyncSession = Depends(get_db)):
    papers = fetch_arxiv_papers(f"id:{arxiv_id}", max_results=1)
    if not papers:
        raise HTTPException(404, "arXiv 论文未找到")
    p = papers[0]
    paper = Paper(
        title=p["title"],
        authors=p["authors"],
        abstract=p["abstract"],
        arxiv_id=p["arxiv_id"],
        source=PaperSource.arxiv,
        category="未分类",
        parsed_markdown=f"# {p['title']}\n\n## Abstract\n\n{p['abstract']}",
        parse_status="completed",
    )
    db.add(paper)
    await db.commit()
    await db.refresh(paper)
    return MessageResponse(message="已从 arXiv 导入", data={"paper_id": paper.id})


@router.post("/search-arxiv")
async def search_arxiv(query: str, max_results: int = 10):
    return fetch_arxiv_papers(query, max_results)


@router.delete("/{paper_id}", response_model=MessageResponse)
async def delete_paper(paper_id: int, db: AsyncSession = Depends(get_db)):
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(404, "论文不存在")

    cancel_pipeline_for_paper(paper_id)

    file_path = Path(paper.file_path) if paper.file_path else None
    task_ids = (
        await db.execute(select(AgentTask.id).where(AgentTask.paper_id == paper_id))
    ).scalars().all()
    if task_ids:
        await db.execute(delete(AgentTrace).where(AgentTrace.task_id.in_(task_ids)))
        await db.execute(delete(AgentTask).where(AgentTask.id.in_(task_ids)))

    await db.execute(delete(Artifact).where(Artifact.paper_id == paper_id))
    await db.delete(paper)
    await db.commit()

    for path in [
        file_path,
        get_data_dir() / "rag_index" / f"paper_{paper_id}.json",
        get_settings().export_dir / f"paper_{paper_id}_presentation.pptx",
        get_settings().export_dir / f"paper_{paper_id}_presentation.json",
        get_settings().export_dir / f"paper_{paper_id}_presentation.md",
    ]:
        if path and path.exists() and path.is_file():
            try:
                path.unlink()
            except OSError:
                pass

    return MessageResponse(message="删除成功")
