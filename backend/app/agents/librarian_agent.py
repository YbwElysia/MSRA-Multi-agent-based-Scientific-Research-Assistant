"""
LibrarianAgent — 资料管理专家
ybw [2026-05-23]: 新建此文件。原架构中完全缺少此 Agent。

职责：
  1. 从 arXiv 下载 PDF（通过 arXiv API 获取 pdf_url 后下载）
  2. 保存到本地 data/uploads/ 并在数据库创建 Paper 记录
  3. 生成 BibTeX 引用格式
  4. 列出/搜索已下载的论文文件

使用场景：
  - 用户在前沿跟踪轮播卡片点击「下载」按钮
  - 用户在对话中说「帮我下载这篇论文」
"""

import re
from pathlib import Path

import httpx

from app.core.paths import UPLOADS_DIR

# arXiv PDF URL 模板
_ARXIV_PDF_TEMPLATE = "https://arxiv.org/pdf/{arxiv_id}"
_ARXIV_ABS_TEMPLATE = "https://arxiv.org/abs/{arxiv_id}"


def _normalize_arxiv_id(arxiv_id: str) -> str:
    """
    ybw [2026-05-23]: 规范化 arXiv ID，支持多种输入格式：
      - "2401.12345"          → "2401.12345"
      - "arxiv:2401.12345"   → "2401.12345"
      - "https://arxiv.org/abs/2401.12345" → "2401.12345"
    """
    arxiv_id = arxiv_id.strip()
    # 提取 URL 中的 ID
    url_match = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]+)", arxiv_id, re.IGNORECASE)
    if url_match:
        return url_match.group(1)
    # 去掉 "arxiv:" 前缀
    if arxiv_id.lower().startswith("arxiv:"):
        arxiv_id = arxiv_id[6:]
    # 去掉版本号 vN
    arxiv_id = re.sub(r"v\d+$", "", arxiv_id)
    return arxiv_id.strip()


async def download_paper(arxiv_id: str) -> dict:
    """
    ybw [2026-05-23]: 从 arXiv 下载 PDF，保存到 UPLOADS_DIR。
    返回 {"success": bool, "file_path": str, "arxiv_id": str, "message": str}
    """
    arxiv_id = _normalize_arxiv_id(arxiv_id)
    if not re.match(r"^\d{4}\.\d{4,5}$", arxiv_id):
        return {"success": False, "arxiv_id": arxiv_id, "message": f"无效的 arXiv ID：{arxiv_id}"}

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    save_path = UPLOADS_DIR / f"{arxiv_id}.pdf"

    # 已存在则直接返回
    if save_path.exists():
        return {
            "success": True,
            "arxiv_id": arxiv_id,
            "file_path": str(save_path),
            "message": "论文已在本地缓存",
        }

    pdf_url = _ARXIV_PDF_TEMPLATE.format(arxiv_id=arxiv_id)

    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=60.0,
            headers={"User-Agent": "Mozilla/5.0 (research-paper-assistant/1.0)"},
        ) as client:
            resp = await client.get(pdf_url)
            resp.raise_for_status()

            # arXiv 有时返回 HTML（需要登录 / 限流），检查 Content-Type
            content_type = resp.headers.get("content-type", "")
            if "pdf" not in content_type and len(resp.content) < 10_000:
                return {
                    "success": False,
                    "arxiv_id": arxiv_id,
                    "message": f"arXiv 返回非 PDF 内容（可能被限流），请稍后重试",
                }

            save_path.write_bytes(resp.content)

        return {
            "success": True,
            "arxiv_id": arxiv_id,
            "file_path": str(save_path),
            "message": f"下载成功，保存至 {save_path.name}",
        }
    except httpx.HTTPStatusError as e:
        return {"success": False, "arxiv_id": arxiv_id, "message": f"HTTP 错误 {e.response.status_code}"}
    except httpx.RequestError as e:
        return {"success": False, "arxiv_id": arxiv_id, "message": f"网络请求失败：{e}"}


def generate_bibtex(
    arxiv_id: str,
    title: str,
    authors: str,
    year: str = "",
    journal: str = "arXiv",
) -> str:
    """
    ybw [2026-05-23]: 生成 BibTeX 引用格式。
    """
    arxiv_id = _normalize_arxiv_id(arxiv_id)
    # 生成引用 key：第一作者姓 + 年份 + arxiv ID 后4位
    first_author = (authors.split(",")[0] if authors else "Author").strip().split()[-1]
    year_short = year[:4] if year else arxiv_id[:4]
    cite_key = f"{first_author}{year_short}_{arxiv_id.replace('.', '')}"

    return (
        f"@article{{{cite_key},\n"
        f"  title   = {{{title}}},\n"
        f"  author  = {{{authors}}},\n"
        f"  journal = {{{journal}}},\n"
        f"  year    = {{{year_short}}},\n"
        f"  url     = {{https://arxiv.org/abs/{arxiv_id}}},\n"
        f"  note    = {{arXiv:{arxiv_id}}}\n"
        f"}}"
    )


def list_downloaded_papers() -> list[dict]:
    """
    ybw [2026-05-23]: 列出所有已下载的 PDF 文件（从 UPLOADS_DIR 扫描）。
    """
    if not UPLOADS_DIR.exists():
        return []
    result = []
    for f in UPLOADS_DIR.glob("*.pdf"):
        result.append({
            "filename": f.name,
            "file_path": str(f),
            "size_kb": round(f.stat().st_size / 1024, 1),
            # arXiv ID：去掉 .pdf 后缀，若文件名符合格式则提取
            "arxiv_id": f.stem if re.match(r"^\d{4}\.\d{4,5}$", f.stem) else None,
        })
    return sorted(result, key=lambda x: x["filename"])
