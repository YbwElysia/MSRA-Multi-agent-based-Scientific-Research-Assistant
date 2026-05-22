"""arXiv 开源数据接入 — 前沿论文采集。"""

import arxiv


def format_arxiv_query(keywords: str) -> str:
    """将「LLM, agent, RAG」转为 arXiv 查询语法。"""
    parts = [k.strip() for k in keywords.replace("，", ",").split(",") if k.strip()]
    if not parts:
        return "all"
    return " OR ".join(f"all:{p}" for p in parts)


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

    papers = []
    try:
        if hasattr(search, "results"):
            iterator = search.results()
        else:
            client = arxiv.Client(page_size=max_results, delay_seconds=3.0, num_retries=3)
            iterator = client.results(search)

        for r in iterator:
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
    except Exception as e:
        err = str(e)
        if "429" in err:
            raise RuntimeError(
                "arXiv 请求过于频繁（HTTP 429），请等待 1～2 分钟后重试，或先点「仅采集 arXiv」减少调用"
            ) from e
        raise RuntimeError(f"arXiv 拉取失败: {err}") from e

    return papers
