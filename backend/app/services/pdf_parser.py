"""开源 PDF 解析 — PyMuPDF 提取文本并结构化为 Markdown。"""

from pathlib import Path

import fitz


def parse_pdf_to_markdown(file_path: str | Path) -> str:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    doc = fitz.open(path)
    parts: list[str] = [f"# {path.stem}\n"]
    for i, page in enumerate(doc):
        text = page.get_text("text").strip()
        if text:
            parts.append(f"\n## Page {i + 1}\n\n{text}\n")
    doc.close()
    return "\n".join(parts)


def extract_metadata(file_path: str | Path) -> dict:
    doc = fitz.open(file_path)
    meta = doc.metadata or {}
    doc.close()
    return {
        "title": meta.get("title") or Path(file_path).stem,
        "author": meta.get("author", ""),
    }
