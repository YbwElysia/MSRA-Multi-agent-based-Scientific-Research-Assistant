"""arXiv open data access for frontier paper collection."""

import time
from http.client import IncompleteRead
from urllib.error import URLError

import arxiv


def format_arxiv_query(keywords: str) -> str:
    """Convert comma-separated keywords into arXiv query syntax."""
    parts = [k.strip() for k in keywords.replace("，", ",").split(",") if k.strip()]
    if not parts:
        return "all"
    return " OR ".join(f"all:{p}" for p in parts)


def _is_retryable_arxiv_error(exc: Exception) -> bool:
    text = str(exc).lower()
    retryable_markers = (
        "incompleteread",
        "connection broken",
        "connection reset",
        "remote end closed",
        "timed out",
        "timeout",
        "temporarily unavailable",
    )
    return isinstance(exc, (IncompleteRead, TimeoutError, ConnectionError, URLError)) or any(
        marker in text for marker in retryable_markers
    )


def fetch_arxiv_papers(query: str, max_results: int = 10, category: str | None = None) -> list[dict]:
    q = format_arxiv_query(query) if query.strip() else "all"
    if category:
        q = f"cat:{category} AND ({q})"

    max_results = max(1, min(max_results, 50))
    search = arxiv.Search(
        query=q,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.SubmittedDate,
    )

    last_error: Exception | None = None
    for attempt in range(3):
        papers = []
        try:
            client = arxiv.Client(page_size=max_results, delay_seconds=3.0, num_retries=3)
            for r in client.results(search):
                entry_id = getattr(r, "entry_id", "") or ""
                arxiv_id = entry_id.split("/")[-1]
                if "arxiv.org/abs/" in entry_id:
                    arxiv_id = entry_id.split("/abs/")[-1]
                papers.append(
                    {
                        "arxiv_id": arxiv_id,
                        "title": r.title,
                        "authors": ", ".join(a.name for a in r.authors),
                        "abstract": r.summary,
                        "published": r.published.isoformat() if r.published else None,
                        "pdf_url": r.pdf_url,
                        "categories": list(r.categories) if r.categories else [],
                    }
                )
            return papers
        except Exception as e:
            last_error = e
            err = str(e)
            if "429" in err:
                raise RuntimeError(
                    "arXiv 请求过于频繁（HTTP 429），请等待 1-2 分钟后重试，或先点“仅采集”减少调用"
                ) from e
            if attempt < 2 and _is_retryable_arxiv_error(e):
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"arXiv 拉取失败: {err}") from e

    raise RuntimeError(f"arXiv 拉取失败: {last_error}")
