"""arXiv open data access for frontier paper collection."""

import time
import xml.etree.ElementTree as ET
from http.client import IncompleteRead
from threading import Lock
from urllib.error import URLError

import arxiv
import httpx

MIN_ARXIV_INTERVAL_SECONDS = 45
TRANSIENT_RETRY_DELAY_SECONDS = 2
ARXIV_API_URL = "https://export.arxiv.org/api/query"
ARXIV_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}

_arxiv_request_lock = Lock()
_last_arxiv_request_finished_at = 0.0


def format_arxiv_query(keywords: str) -> str:
    """Build a plain, broad arXiv query without boolean operators."""
    raw = (keywords or "").strip()
    if raw.lower().startswith("id:"):
        return raw
    parts = [k.strip() for k in keywords.replace("，", ",").split(",") if k.strip()]
    if not parts:
        return "all"
    return " ".join(parts)


def _is_arxiv_rate_limit_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "429" in text or "too many requests" in text or "rate limit" in text


def _is_transient_arxiv_read_error(exc: Exception) -> bool:
    text = str(exc).lower()
    markers = (
        "incompleteread",
        "connection broken",
        "connection reset",
        "peer closed connection",
        "complete message body",
        "remote end closed",
        "timed out",
        "timeout",
        "temporarily unavailable",
    )
    return isinstance(exc, (IncompleteRead, TimeoutError, ConnectionError, URLError)) or any(
        marker in text for marker in markers
    )


def _wait_for_global_rate_limit(enforce_interval: bool = True) -> None:
    global _last_arxiv_request_finished_at

    with _arxiv_request_lock:
        now = time.monotonic()
        next_allowed_at = _last_arxiv_request_finished_at + MIN_ARXIV_INTERVAL_SECONDS if enforce_interval else now
        if enforce_interval and now < next_allowed_at:
            time.sleep(next_allowed_at - now)


def _mark_arxiv_request_finished() -> None:
    global _last_arxiv_request_finished_at
    with _arxiv_request_lock:
        _last_arxiv_request_finished_at = time.monotonic()


def _paper_from_atom_entry(entry: ET.Element) -> dict:
    entry_id = (entry.findtext("atom:id", default="", namespaces=ATOM_NS) or "").strip()
    arxiv_id = entry_id.split("/")[-1]
    if "arxiv.org/abs/" in entry_id:
        arxiv_id = entry_id.split("/abs/")[-1]
    pdf_url = ""
    for link in entry.findall("atom:link", ATOM_NS):
        if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
            pdf_url = link.attrib.get("href", "")
            break
    if not pdf_url and arxiv_id:
        pdf_url = f"https://arxiv.org/pdf/{arxiv_id}"
    authors = [
        (author.findtext("atom:name", default="", namespaces=ATOM_NS) or "").strip()
        for author in entry.findall("atom:author", ATOM_NS)
    ]
    categories = [cat.attrib.get("term", "") for cat in entry.findall("atom:category", ATOM_NS) if cat.attrib.get("term")]
    return {
        "arxiv_id": arxiv_id,
        "title": " ".join((entry.findtext("atom:title", default="", namespaces=ATOM_NS) or "").split()),
        "authors": ", ".join(a for a in authors if a),
        "abstract": " ".join((entry.findtext("atom:summary", default="", namespaces=ATOM_NS) or "").split()),
        "published": entry.findtext("atom:published", default=None, namespaces=ATOM_NS),
        "pdf_url": pdf_url,
        "categories": categories,
    }


def _fetch_with_httpx(search_query: str, max_results: int, enforce_interval: bool = True) -> list[dict]:
    _wait_for_global_rate_limit(enforce_interval=enforce_interval)
    params = {
        "start": 0,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    if search_query.lower().startswith("id:"):
        params["id_list"] = search_query[3:].strip()
    else:
        params["search_query"] = "all" if search_query == "all" else f"all:{search_query}"

    try:
        with httpx.Client(
            timeout=ARXIV_TIMEOUT,
            headers={
                "User-Agent": "research-paper-assistant/0.1",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        ) as client:
            response = client.get(ARXIV_API_URL, params=params)
            if response.status_code == 429:
                raise RuntimeError("HTTP 429 Too Many Requests")
            response.raise_for_status()
            root = ET.fromstring(response.content)
            return [_paper_from_atom_entry(entry) for entry in root.findall("atom:entry", ATOM_NS)]
    finally:
        _mark_arxiv_request_finished()


def _fetch_with_arxiv_package_legacy(search: arxiv.Search, max_results: int, enforce_interval: bool = True) -> list[dict]:
    """Legacy arxiv package implementation kept for quick rollback."""
    _wait_for_global_rate_limit(enforce_interval=enforce_interval)
    try:
        papers = []
        client = arxiv.Client(page_size=max_results, delay_seconds=3.0, num_retries=0)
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
    finally:
        _mark_arxiv_request_finished()


def fetch_arxiv_papers(query: str, max_results: int = 10, category: str | None = None) -> list[dict]:
    q = format_arxiv_query(query) if query.strip() else "all"

    max_results = max(1, min(max_results, 50))
    search = arxiv.Search(
        query=q,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.SubmittedDate,
    )

    try:
        return _fetch_with_httpx(q, max_results)
        # Rollback path:
        # return _fetch_with_arxiv_package_legacy(search, max_results)
    except Exception as e:
        if _is_arxiv_rate_limit_error(e):
            raise RuntimeError("arXiv 请求频繁，请稍后重试（HTTP 429）") from e
        last_error = e
        if _is_transient_arxiv_read_error(e):
            time.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
            try:
                retry_max_results = min(max_results, 5)
                return _fetch_with_httpx(q, retry_max_results, enforce_interval=False)
                # Rollback path:
                # return _fetch_with_arxiv_package_legacy(search, retry_max_results, enforce_interval=False)
            except Exception as retry_error:
                if _is_arxiv_rate_limit_error(retry_error):
                    raise RuntimeError("arXiv 请求频繁，请稍后重试（HTTP 429），这不是断流快速重试") from retry_error
                last_error = retry_error
            raise RuntimeError(f"arXiv 连接中断，已用较小批量快速重试 1 次仍失败: {last_error}") from last_error
        raise RuntimeError(f"arXiv 拉取失败: {e}") from e
