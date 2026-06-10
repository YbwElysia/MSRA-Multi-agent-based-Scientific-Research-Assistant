"""arXiv open data access for frontier paper collection."""

from __future__ import annotations

import os
import re
import time
import xml.etree.ElementTree as ET
from html import unescape
from html.parser import HTMLParser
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
ARXIV_RSS_URL_TEMPLATE = "https://rss.arxiv.org/rss/{archive}"
ARXIV_SEARCH_URL = "https://arxiv.org/search/"
ARXIV_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
RSS_CANDIDATE_MULTIPLIER = 5

_arxiv_request_lock = Lock()
_last_arxiv_request_finished_at = 0.0


def format_arxiv_query(keywords: str) -> str:
    """Build a plain, broad arXiv query without boolean operators."""
    raw = (keywords or "").strip()
    if raw.lower().startswith("id:"):
        return raw
    parts = [k.strip() for k in raw.replace("，", ",").split(",") if k.strip()]
    if not parts:
        return "all"
    return " ".join(parts)


def _proxy_env_snapshot() -> dict[str, str]:
    keys = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
    return {key: os.environ.get(key, "") for key in keys if os.environ.get(key)}


def _looks_like_proxy_refusal(exc: Exception) -> bool:
    text = str(exc).lower()
    if "winerror 10061" not in text and "connection refused" not in text:
        return False
    proxy_text = " ".join(_proxy_env_snapshot().values()).lower()
    return bool(proxy_text) and ("127.0.0.1" in proxy_text or "localhost" in proxy_text)


def _is_arxiv_rate_limit_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "429" in text or "too many requests" in text or "rate limit" in text


def _is_transient_arxiv_read_error(exc: Exception) -> bool:
    text = str(exc).lower()
    markers = (
        "incompleteread",
        "connection broken",
        "connection reset",
        "connection refused",
        "peer closed connection",
        "complete message body",
        "remote end closed",
        "timed out",
        "timeout",
        "temporarily unavailable",
        "winerror 10061",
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


def _category_query(category: str | None) -> str:
    normalized = (category or "").strip().lower()
    if not normalized or normalized == "all":
        return ""
    if "." in normalized:
        return f"cat:{normalized}"
    return f"cat:{normalized}.*"


def _build_search_query(term: str, category: str | None) -> str:
    category_part = _category_query(category)
    if term == "all":
        return category_part or "all"
    keyword_part = f"all:{term}"
    return f"{category_part} AND {keyword_part}" if category_part else keyword_part


def _archive_for_rss(category: str | None) -> str:
    normalized = (category or "").strip().lower()
    if not normalized or normalized == "all":
        return "cs"
    return normalized.split(".", 1)[0]


def _term_tokens(term: str) -> list[str]:
    if term == "all" or term.lower().startswith("id:"):
        return []
    return [token.lower() for token in re.findall(r"[a-zA-Z0-9][a-zA-Z0-9.+_-]*", term) if len(token) > 1]


def _matches_term(paper: dict, term: str) -> bool:
    tokens = _term_tokens(term)
    if not tokens:
        return True
    haystack = f"{paper.get('title', '')} {paper.get('abstract', '')} {paper.get('authors', '')}".lower()
    return all(token in haystack for token in tokens[:8])


def _extract_arxiv_id(text: str) -> str:
    match = re.search(r"(\d{4}\.\d{4,5})(?:v\d+)?", text or "")
    return match.group(1) if match else ""


def _request_bytes(
    url: str,
    *,
    params: dict | None = None,
    trust_env: bool = True,
) -> bytes:
    with httpx.Client(
        timeout=ARXIV_TIMEOUT,
        headers={"User-Agent": "research-paper-assistant/0.1"},
        follow_redirects=True,
        trust_env=trust_env,
    ) as client:
        response = client.get(url, params=params)
        if response.status_code == 429:
            raise RuntimeError("HTTP 429 Too Many Requests")
        response.raise_for_status()
        return response.content


class _ArxivSearchHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.papers: list[dict] = []
        self._paper: dict | None = None
        self._capture = ""
        self._text: list[str] = []
        self._abstract_prefix_pending = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        classes = set(attr.get("class", "").split())
        if tag == "li" and "arxiv-result" in classes:
            self._paper = {"arxiv_id": "", "title": "", "authors": "", "abstract": "", "published": None}
        if self._paper is None:
            return
        if tag == "a" and "/abs/" in attr.get("href", ""):
            self._paper["arxiv_id"] = _extract_arxiv_id(attr.get("href", ""))
        elif tag == "p" and "title" in classes:
            self._start_capture("title")
        elif tag == "p" and "authors" in classes:
            self._start_capture("authors")
        elif tag == "span" and "abstract-full" in classes:
            self._start_capture("abstract")
            self._abstract_prefix_pending = True

    def handle_endtag(self, tag: str) -> None:
        if self._paper is None:
            return
        if tag == "li":
            if self._paper.get("arxiv_id") and self._paper.get("title"):
                arxiv_id = self._paper["arxiv_id"]
                self._paper["pdf_url"] = f"https://arxiv.org/pdf/{arxiv_id}"
                self._paper["categories"] = []
                self.papers.append(self._paper)
            self._paper = None
            self._capture = ""
            self._text = []
            return
        if self._capture and tag in {"p", "span"}:
            text = " ".join(unescape("".join(self._text)).split())
            if self._capture == "abstract":
                text = re.sub(r"^Abstract:\s*", "", text, flags=re.IGNORECASE)
            if self._capture == "authors":
                text = re.sub(r"^Authors?:\s*", "", text, flags=re.IGNORECASE)
            self._paper[self._capture] = text
            self._capture = ""
            self._text = []
            self._abstract_prefix_pending = False

    def handle_data(self, data: str) -> None:
        if not self._capture:
            return
        if self._abstract_prefix_pending and data.strip().lower() == "less":
            return
        self._text.append(data)

    def _start_capture(self, field: str) -> None:
        self._capture = field
        self._text = []


def _fetch_with_httpx(
    search_query: str,
    max_results: int,
    *,
    start: int = 0,
    enforce_interval: bool = True,
    category: str | None = None,
    trust_env: bool = True,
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
        params["search_query"] = _build_search_query(search_query, category)

    try:
        with httpx.Client(
            timeout=ARXIV_TIMEOUT,
            headers={"User-Agent": "research-paper-assistant/0.1"},
            trust_env=trust_env,
        ) as client:
            response = client.get(ARXIV_API_URL, params=params)
            if response.status_code == 429:
                raise RuntimeError("HTTP 429 Too Many Requests")
            response.raise_for_status()
            root = ET.fromstring(response.content)
            return [_paper_from_atom_entry(entry) for entry in root.findall("atom:entry", ATOM_NS)]
    finally:
        _mark_arxiv_request_finished()


def _fetch_with_rss(
    term: str,
    max_results: int,
    *,
    category: str | None = None,
    enforce_interval: bool = True,
    trust_env: bool = True,
) -> list[dict]:
    if term.lower().startswith("id:"):
        return []
    _wait_for_global_rate_limit(enforce_interval=enforce_interval)
    try:
        archive = _archive_for_rss(category)
        content = _request_bytes(ARXIV_RSS_URL_TEMPLATE.format(archive=archive), trust_env=trust_env)
        root = ET.fromstring(content)
        papers = []
        for item in root.findall(".//item"):
            link = (item.findtext("link") or "").strip()
            arxiv_id = _extract_arxiv_id(link)
            paper = {
                "arxiv_id": arxiv_id,
                "title": " ".join((item.findtext("title") or "").split()),
                "authors": "",
                "abstract": " ".join((item.findtext("description") or "").split()),
                "published": item.findtext("pubDate"),
                "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}" if arxiv_id else "",
                "categories": [archive],
            }
            if arxiv_id and _matches_term(paper, term):
                papers.append(paper)
            if len(papers) >= max_results:
                break
        return papers
    finally:
        _mark_arxiv_request_finished()


def _fetch_with_html_search(
    term: str,
    max_results: int,
    *,
    start: int = 0,
    category: str | None = None,
    enforce_interval: bool = True,
    trust_env: bool = True,
) -> list[dict]:
    if term.lower().startswith("id:"):
        query = term[3:].strip()
    elif term == "all":
        query = _archive_for_rss(category)
    else:
        query = term

    _wait_for_global_rate_limit(enforce_interval=enforce_interval)
    try:
        params = {
            "query": query,
            "searchtype": "all",
            "abstracts": "show",
            "order": "-announced_date_first",
            "size": max(25, min(50, max_results * RSS_CANDIDATE_MULTIPLIER)),
            "start": start,
        }
        content = _request_bytes(ARXIV_SEARCH_URL, params=params, trust_env=trust_env)
        parser = _ArxivSearchHTMLParser()
        parser.feed(content.decode("utf-8", errors="replace"))
        papers = [paper for paper in parser.papers if _matches_term(paper, term)]
        return papers[:max_results]
    finally:
        _mark_arxiv_request_finished()


def _fetch_with_arxiv_package_legacy(search: arxiv.Search, max_results: int, enforce_interval: bool = True) -> list[dict]:
    """Legacy arxiv package implementation kept for quick rollback."""
    _wait_for_global_rate_limit(enforce_interval=enforce_interval)
    try:
        papers = []
        client = arxiv.Client(page_size=max_results, delay_seconds=3.0, num_retries=0)
        for result in client.results(search):
            entry_id = getattr(result, "entry_id", "") or ""
            arxiv_id = entry_id.split("/")[-1]
            if "arxiv.org/abs/" in entry_id:
                arxiv_id = entry_id.split("/abs/")[-1]
            papers.append(
                {
                    "arxiv_id": arxiv_id,
                    "title": result.title,
                    "authors": ", ".join(author.name for author in result.authors),
                    "abstract": result.summary,
                    "published": result.published.isoformat() if result.published else None,
                    "pdf_url": result.pdf_url,
                    "categories": list(result.categories) if result.categories else [],
                }
            )
        return papers
    finally:
        _mark_arxiv_request_finished()


def _fetch_batch_once(
    term: str,
    limit: int,
    start: int,
    enforce_interval: bool,
    category: str | None,
) -> tuple[list[dict], str | None]:
    source_errors: list[str] = []

    def _call_source(source: str, *, trust_env: bool = True) -> list[dict]:
        if source == "api":
            return _fetch_with_httpx(
                term,
                limit,
                start=start,
                enforce_interval=enforce_interval,
                category=category,
                trust_env=trust_env,
            )
        if source == "rss":
            return _fetch_with_rss(
                term,
                max(limit * RSS_CANDIDATE_MULTIPLIER, limit),
                category=category,
                enforce_interval=False,
                trust_env=trust_env,
            )[:limit]
        return _fetch_with_html_search(
            term,
            limit,
            start=start,
            category=category,
            enforce_interval=False,
            trust_env=trust_env,
        )

    def _try_source(source: str, label: str) -> tuple[list[dict], str | None] | None:
        try:
            papers = _call_source(source)
            if papers:
                note = None if source == "api" else f"官方 API 失败后已改用 {label} 获取"
                return papers, note
            source_errors.append(f"{label}: 返回空结果")
            return None
        except Exception as exc:
            if _looks_like_proxy_refusal(exc):
                try:
                    papers = _call_source(source, trust_env=False)
                    if papers:
                        note = f"{label} 检测到本机代理端口拒绝连接，已改用直连获取"
                        if source != "api":
                            note = f"官方 API 失败后，{note}"
                        return papers, note
                except Exception as direct_error:
                    source_errors.append(f"{label}: 代理拒绝且直连失败：{direct_error}")
                    return None
            source_errors.append(f"{label}: {exc}")
            return None

    for source, label in (("api", "arXiv API"), ("rss", "arXiv RSS"), ("html", "arXiv 搜索页")):
        result = _try_source(source, label)
        if result is not None:
            return result

    detail = "; ".join(source_errors[-3:]) if source_errors else "无可用源"
    raise RuntimeError(f"arXiv 多源拉取失败：{detail}")


def _fetch_batch_with_fallback(
    term: str,
    limit: int,
    start: int,
    enforce_interval: bool,
    category: str | None,
) -> tuple[list[dict], str | None]:
    """Fetch one batch. On transient read errors, retry with 3 papers, then 1 paper."""
    try:
        return _fetch_batch_once(term, limit, start, enforce_interval, category)
    except Exception as exc:
        if _is_arxiv_rate_limit_error(exc):
            raise RuntimeError("arXiv 请求频繁（HTTP 429），请稍后重试。") from exc
        if not _is_transient_arxiv_read_error(exc):
            raise

        time.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
        retry_limit = min(limit, 3)
        try:
            batch, note = _fetch_batch_once(term, retry_limit, start, False, category)
            fallback_note = "连接中断后已用 3 篇小批量重试成功"
            return batch, f"{fallback_note}；{note}" if note else fallback_note
        except Exception as retry_error:
            if _is_arxiv_rate_limit_error(retry_error):
                raise RuntimeError("arXiv 请求频繁（HTTP 429），请稍后重试。") from retry_error
            if not _is_transient_arxiv_read_error(retry_error) or retry_limit <= 1:
                raise

            try:
                batch, note = _fetch_batch_once(term, 1, start, False, category)
                fallback_note = "连接中断，3 篇重试失败后已降级到 1 篇"
                return batch, f"{fallback_note}；{note}" if note else fallback_note
            except Exception as final_retry_error:
                if _is_arxiv_rate_limit_error(final_retry_error):
                    raise RuntimeError("arXiv 请求频繁（HTTP 429），请稍后重试。") from final_retry_error
                raise RuntimeError(
                    f"arXiv 连接中断，3 篇和 1 篇降级重试仍失败：{final_retry_error}"
                ) from final_retry_error


def fetch_arxiv_papers_with_meta(query: str, max_results: int = 10, category: str | None = None) -> tuple[list[dict], dict]:
    """Fetch arXiv papers in stable 5-item batches and return execution metadata."""
    max_results = max(1, min(max_results, 50))
    term = format_arxiv_query(query)
    is_id_query = term.lower().startswith("id:")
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
            batch, fallback_note = _fetch_batch_with_fallback(term, limit, start, enforce_interval, category)
            if fallback_note:
                fallback_notes.append(f"第 {index + 1} 批：{fallback_note}")
            # Rollback path:
            # search = arxiv.Search(query=term, max_results=limit, sort_by=arxiv.SortCriterion.SubmittedDate)
            # batch = _fetch_with_arxiv_package_legacy(search, limit, enforce_interval=enforce_interval)
        except Exception as exc:
            stopped_reason = f"第 {index + 1} 批 arXiv 拉取失败：{exc}"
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
            "query": term,
            "category": category,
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
    raise RuntimeError(f"arXiv 拉取失败，所有分批请求均未成功：{detail}")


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
    search = arxiv.Search(query=q, max_results=max_results, sort_by=arxiv.SortCriterion.SubmittedDate)
    try:
        return _fetch_with_httpx(q, max_results, category=category)
        # Rollback path:
        # return _fetch_with_arxiv_package_legacy(search, max_results)
    except Exception as exc:
        if _is_arxiv_rate_limit_error(exc):
            raise RuntimeError("arXiv 请求频繁，请稍后重试（HTTP 429）。") from exc
        if _is_transient_arxiv_read_error(exc):
            try:
                return _fetch_with_httpx(q, min(max_results, 3), enforce_interval=False, category=category)
                # Rollback path:
                # return _fetch_with_arxiv_package_legacy(search, min(max_results, 3), enforce_interval=False)
            except Exception as retry_error:
                raise RuntimeError(
                    f"arXiv 连接中断，已用 3 篇小批量快速重试仍失败：{retry_error}"
                ) from retry_error
        raise RuntimeError(f"arXiv 拉取失败：{exc}") from exc
