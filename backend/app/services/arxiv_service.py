"""arXiv open data access for frontier paper collection."""

import re
import time
import xml.etree.ElementTree as ET
from http.client import IncompleteRead
from math import ceil
from threading import Lock
from urllib.error import URLError

import arxiv
import httpx

MIN_ARXIV_INTERVAL_SECONDS = 10
TRANSIENT_RETRY_DELAY_SECONDS = 2
ARXIV_BATCH_SIZE = 5
ARXIV_MAX_BATCHES = 3
ARXIV_API_URL = "https://export.arxiv.org/api/query"
ARXIV_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
TERM_SPLIT_RE = re.compile(r"[,，;\n\r]+")
FORBIDDEN_QUERY_RE = re.compile(r"\b(AND|OR|NOT|cat)\b|[()\"']", re.IGNORECASE)

_arxiv_request_lock = Lock()
_last_arxiv_request_finished_at = 0.0


def _clean_term(value: str) -> str:
    term = FORBIDDEN_QUERY_RE.sub(" ", str(value or ""))
    term = " ".join(term.strip().split())
    return term[:80].strip(" ,，;")


def split_query_terms(query: str) -> list[str]:
    raw = (query or "").strip()
    if not raw:
        return ["all"]
    if raw.lower().startswith("id:"):
        return [raw]
    terms = [_clean_term(part) for part in TERM_SPLIT_RE.split(raw)]
    terms = [term for term in terms if term]
    return terms[:2] or ["all"]


def format_arxiv_query(keywords: str) -> str:
    """Return clean comma-separated search phrases for display and metadata."""
    terms = split_query_terms(keywords)
    if len(terms) == 1 and terms[0].lower().startswith("id:"):
        return terms[0]
    return ", ".join(terms)


def build_arxiv_search_query(search_query: str) -> str:
    terms = split_query_terms(search_query)
    if len(terms) == 1 and terms[0].lower().startswith("id:"):
        return terms[0]
    if terms == ["all"]:
        return "all"
    clauses = []
    for term in terms:
        if " " in term:
            clauses.append(f'all:"{term}"')
        else:
            clauses.append(f"all:{term}")
    return " OR ".join(clauses)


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


def _fetch_with_httpx(
    search_query: str,
    max_results: int,
    *,
    start: int = 0,
    enforce_interval: bool = True,
) -> list[dict]:
    _wait_for_global_rate_limit(enforce_interval=enforce_interval)
    params = {
        "start": start,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    if search_query.lower().startswith("id:"):
        params["id_list"] = search_query[3:].strip()
    else:
        params["search_query"] = build_arxiv_search_query(search_query)

    try:
        with httpx.Client(
            timeout=ARXIV_TIMEOUT,
            headers={"User-Agent": "research-paper-assistant/0.1"},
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


def _fetch_batch_with_fallback(term: str, limit: int, start: int, enforce_interval: bool) -> tuple[list[dict], str | None]:
    """Fetch one batch. On transient read errors, retry with 3 papers, then 1 paper."""
    try:
        return _fetch_with_httpx(term, limit, start=start, enforce_interval=enforce_interval), None
    except Exception as exc:
        if _is_arxiv_rate_limit_error(exc):
            raise RuntimeError("arXiv 请求频繁（HTTP 429），这不是连接中断快速重试") from exc
        if not _is_transient_arxiv_read_error(exc):
            raise

        time.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
        retry_limit = min(limit, 3)
        try:
            return _fetch_with_httpx(term, retry_limit, start=start, enforce_interval=False), (
                "连接中断后已用 3 篇小批量重试成功"
            )
        except Exception as retry_error:
            if _is_arxiv_rate_limit_error(retry_error):
                raise RuntimeError("arXiv 请求频繁（HTTP 429），这不是连接中断快速重试") from retry_error
            if not _is_transient_arxiv_read_error(retry_error) or retry_limit <= 1:
                raise

            try:
                return _fetch_with_httpx(term, 1, start=start, enforce_interval=False), (
                    "连接中断，3 篇重试失败后已降级到 1 篇"
                )
            except Exception as final_retry_error:
                if _is_arxiv_rate_limit_error(final_retry_error):
                    raise RuntimeError("arXiv 请求频繁（HTTP 429），这不是连接中断快速重试") from final_retry_error
                raise RuntimeError(
                    f"arXiv 连接中断，3 篇和 1 篇降级重试仍失败: {final_retry_error}"
                ) from final_retry_error


def fetch_arxiv_papers_with_meta(query: str, max_results: int = 10, category: str | None = None) -> tuple[list[dict], dict]:
    """Fetch arXiv papers with a backend-built OR query and stable 5-item pages."""
    max_results = max(1, min(max_results, 50))
    clean_query = format_arxiv_query(query)
    arxiv_query = build_arxiv_search_query(clean_query)
    is_id_query = clean_query.lower().startswith("id:")
    batch_size = max_results if is_id_query else ARXIV_BATCH_SIZE
    max_batches = 1 if is_id_query else min(ARXIV_MAX_BATCHES, ceil(max_results / ARXIV_BATCH_SIZE))

    papers: list[dict] = []
    seen_ids: set[str] = set()
    errors: list[str] = []
    batches_attempted = 0
    batches_succeeded = 0
    fallback_notes: list[str] = []
    stopped_reason = ""

    for index in range(max_batches):
        if len(papers) >= max_results:
            break
        start = 0 if is_id_query else index * ARXIV_BATCH_SIZE
        limit = min(batch_size, max_results - len(papers))
        enforce_interval = index > 0
        batches_attempted += 1
        try:
            batch, fallback_note = _fetch_batch_with_fallback(clean_query, limit, start, enforce_interval)
            if fallback_note:
                fallback_notes.append(f"第 {index + 1} 批：{fallback_note}")
            # Rollback path:
            # search = arxiv.Search(query=arxiv_query, max_results=limit, sort_by=arxiv.SortCriterion.SubmittedDate)
            # batch = _fetch_with_arxiv_package_legacy(search, limit, enforce_interval=enforce_interval)
        except Exception as exc:
            stopped_reason = f"第 {index + 1} 批 arXiv 拉取失败: {exc}"
            errors.append(stopped_reason)
            if papers and _is_arxiv_rate_limit_error(exc):
                break
            continue

        batches_succeeded += 1
        for paper in batch:
            arxiv_id = paper.get("arxiv_id")
            if not arxiv_id or arxiv_id in seen_ids:
                continue
            seen_ids.add(arxiv_id)
            papers.append(paper)
            if len(papers) >= max_results:
                break

    if papers:
        partial_reason = stopped_reason or ("；".join(fallback_notes) if fallback_notes else None)
        meta = {
            "requested": max_results,
            "fetched": len(papers),
            "query": clean_query,
            "arxiv_query": arxiv_query,
            "terms": split_query_terms(clean_query),
            "batch_size": batch_size,
            "batch_interval_seconds": MIN_ARXIV_INTERVAL_SECONDS,
            "batches_attempted": batches_attempted,
            "batches_succeeded": batches_succeeded,
            "max_batches": max_batches,
            "fallback_notes": fallback_notes,
            "partial": len(papers) < max_results or bool(stopped_reason),
            "partial_reason": partial_reason,
        }
        return papers, meta

    detail = "; ".join(errors[-3:]) if errors else "无可用结果"
    raise RuntimeError(f"arXiv 拉取失败，所有分批请求均未成功: {detail}")


def fetch_arxiv_papers(query: str, max_results: int = 10, category: str | None = None) -> list[dict]:
    papers, _ = fetch_arxiv_papers_with_meta(query, max_results=max_results, category=category)
    return papers


def fetch_arxiv_papers_single_request_legacy(
    query: str,
    max_results: int = 10,
    category: str | None = None,
) -> list[dict]:
    """Legacy single-request implementation kept for rollback."""
    q = format_arxiv_query(query) if query.strip() else "all"
    max_results = max(1, min(max_results, 50))
    search = arxiv.Search(query=build_arxiv_search_query(q), max_results=max_results, sort_by=arxiv.SortCriterion.SubmittedDate)
    try:
        return _fetch_with_httpx(q, max_results)
        # Rollback path:
        # return _fetch_with_arxiv_package_legacy(search, max_results)
    except Exception as exc:
        if _is_arxiv_rate_limit_error(exc):
            raise RuntimeError("arXiv 请求频繁，请稍后重试（HTTP 429）") from exc
        if _is_transient_arxiv_read_error(exc):
            try:
                return _fetch_with_httpx(q, min(max_results, 3), enforce_interval=False)
                # Rollback path:
                # return _fetch_with_arxiv_package_legacy(search, min(max_results, 3), enforce_interval=False)
            except Exception as retry_error:
                raise RuntimeError(f"arXiv 连接中断，已用 3 篇小批量快速重试仍失败: {retry_error}") from retry_error
        raise RuntimeError(f"arXiv 拉取失败: {exc}") from exc
