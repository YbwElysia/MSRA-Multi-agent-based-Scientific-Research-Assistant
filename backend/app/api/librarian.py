"""
LibrarianAgent API — 论文下载与文件管理
ybw [2026-05-23]: 新建此文件。

端点：
  POST /api/librarian/download          下载 arXiv 论文 PDF
  GET  /api/librarian/papers            列出已下载论文
  GET  /api/librarian/bibtex/{arxiv_id} 获取 BibTeX 引用
"""

from fastapi import APIRouter
from pydantic import BaseModel

from app.agents import librarian_agent

router = APIRouter()


class DownloadRequest(BaseModel):
    arxiv_id: str
    title: str = ""
    authors: str = ""


class DownloadResponse(BaseModel):
    success: bool
    arxiv_id: str
    file_path: str = ""
    message: str


class BibTexResponse(BaseModel):
    arxiv_id: str
    bibtex: str


@router.post("/download", response_model=DownloadResponse)
async def download_paper(body: DownloadRequest):
    """
    ybw [2026-05-23]: 从 arXiv 下载 PDF 到本地。
    由前沿跟踪轮播卡片的「下载」按钮触发。
    """
    result = await librarian_agent.download_paper(body.arxiv_id)
    return DownloadResponse(**result)


@router.get("/papers")
async def list_papers():
    """ybw [2026-05-23]: 列出已下载到本地的所有 PDF 论文。"""
    return librarian_agent.list_downloaded_papers()


@router.get("/bibtex/{arxiv_id}", response_model=BibTexResponse)
async def get_bibtex(arxiv_id: str, title: str = "", authors: str = "", year: str = ""):
    """ybw [2026-05-23]: 生成指定论文的 BibTeX 引用格式。"""
    bibtex = librarian_agent.generate_bibtex(
        arxiv_id=arxiv_id,
        title=title or arxiv_id,
        authors=authors,
        year=year,
    )
    return BibTexResponse(arxiv_id=arxiv_id, bibtex=bibtex)
