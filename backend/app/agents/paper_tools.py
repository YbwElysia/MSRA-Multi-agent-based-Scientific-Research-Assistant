"""Small deterministic tools used by paper agents.

These tools are intentionally local and predictable. The LLM plans which tools
to call; Python executes them and records the observations in AgentTrace.
"""

from __future__ import annotations

import re
from typing import Any


def _compact(text: str, limit: int = 1200) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


def _blocks(text: str) -> list[str]:
    parts = re.split(r"\n(?=#{1,4}\s+)|\n\s*\n", text or "")
    return [p.strip() for p in parts if p and len(p.strip()) > 40]


def tool_section_locator(paper_text: str, keywords: list[str] | None = None, limit: int = 5) -> dict[str, Any]:
    keywords = [k.lower() for k in (keywords or []) if k]
    if not keywords:
        keywords = [
            "abstract",
            "introduction",
            "method",
            "model",
            "experiment",
            "conclusion",
        ]

    matches = []
    for block in _blocks(paper_text):
        low = block.lower()
        score = sum(1 for k in keywords if k in low)
        heading = block.splitlines()[0][:120]
        if score:
            matches.append({"heading": heading, "score": score, "text": _compact(block, 1500)})

    matches.sort(key=lambda x: x["score"], reverse=True)
    return {
        "tool": "section_locator",
        "keywords": keywords,
        "sections": matches[:limit],
    }


def tool_formula_extractor(paper_text: str, limit: int = 12) -> dict[str, Any]:
    lines = (paper_text or "").splitlines()
    formulas = []
    formula_pattern = re.compile(r"(\$.*?\$|\\\[|\\\]|\\begin\{equation\}|\\end\{equation\}|\([0-9]{1,3}\))")

    for i, line in enumerate(lines):
        if formula_pattern.search(line) or re.search(r"[A-Za-z]\s*=\s*|\\sum|\\frac|\\argmax|\\softmax", line):
            start = max(0, i - 2)
            end = min(len(lines), i + 3)
            context = "\n".join(lines[start:end])
            formulas.append({"line": i + 1, "context": _compact(context, 900)})
            if len(formulas) >= limit:
                break

    return {"tool": "formula_extractor", "formulas": formulas}


def tool_figure_table_extractor(paper_text: str, limit: int = 12) -> dict[str, Any]:
    pattern = re.compile(r"^\s*((?:Figure|Fig\.?|Table)\s+\d+[:.\s].*)$", re.IGNORECASE)
    items = []
    lines = (paper_text or "").splitlines()

    for i, line in enumerate(lines):
        if pattern.search(line):
            context = "\n".join(lines[i : min(len(lines), i + 4)])
            items.append({"line": i + 1, "caption": _compact(context, 900)})
            if len(items) >= limit:
                break

    return {"tool": "figure_table_extractor", "items": items}


def tool_method_module_extractor(implementation_notes: str, limit: int = 10) -> dict[str, Any]:
    candidates = []
    patterns = [
        r"\bmodel\b",
        r"\bmodule\b",
        r"\blayer\b",
        r"\bencoder\b",
        r"\bdecoder\b",
        r"\battention\b",
        r"\btraining\b",
        r"\bloss\b",
        r"\bdataset\b",
        r"\bevaluation\b",
    ]
    for block in _blocks(implementation_notes):
        low = block.lower()
        score = sum(1 for p in patterns if re.search(p, low))
        if score:
            candidates.append({"score": score, "text": _compact(block, 1000)})

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return {"tool": "method_module_extractor", "modules": candidates[:limit]}


def tool_dependency_infer(text: str) -> dict[str, Any]:
    low = (text or "").lower()
    deps = {"numpy", "pandas", "scikit-learn", "matplotlib"}
    reasons = []
    if any(k in low for k in ["torch", "neural", "embedding", "transformer", "attention", "lstm", "gru"]):
        deps.add("torch")
        reasons.append("deep learning or neural sequence model terms found")
    if any(k in low for k in ["graph", "node", "edge", "gnn"]):
        deps.add("networkx")
        reasons.append("graph-related terms found")
    if any(k in low for k in ["trajectory", "location", "mobility", "gps"]):
        deps.add("geopandas")
        reasons.append("spatial or mobility terms found")
    if any(k in low for k in ["yaml", "config", "experiment"]):
        deps.add("pyyaml")
        reasons.append("experiment/configuration terms found")

    return {"tool": "dependency_infer", "dependencies": sorted(deps), "reasons": reasons}


TOOL_REGISTRY = {
    "section_locator": tool_section_locator,
    "formula_extractor": tool_formula_extractor,
    "figure_table_extractor": tool_figure_table_extractor,
    "method_module_extractor": tool_method_module_extractor,
    "dependency_infer": tool_dependency_infer,
}

