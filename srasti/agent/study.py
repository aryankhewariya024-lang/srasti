"""SRASTI Study Mode — structured topic explanations, book/PDF section lookup, and revision helpers."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from pypdf import PdfReader


def search_book_or_notes(file_path: str, topic_query: str = "", max_chars: int = 7500) -> dict[str, Any]:
    """Read a textbook PDF or study notes file, extracting sections relevant to `topic_query`."""
    expanded = os.path.expandvars(os.path.expanduser(file_path.strip()))
    p = Path(expanded)
    if not p.is_absolute():
        for base in (Path.home() / "Documents", Path.home() / "Downloads", Path.home() / "Desktop", Path.home()):
            cand = (base / p).resolve()
            if cand.exists():
                p = cand
                break
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": f"Book or study file not found: {file_path}"}

    q = topic_query.strip().lower()
    ext = p.suffix.lower()
    try:
        if ext == ".pdf":
            reader = PdfReader(str(p))
            matched_pages: list[str] = []
            fallback_pages: list[str] = []
            for idx, page in enumerate(reader.pages[:350], start=1):
                txt = (page.extract_text() or "").strip()
                if not txt:
                    continue
                if len(fallback_pages) < 5:
                    fallback_pages.append(f"[Page {idx}]\n{txt}")
                if q and q in txt.lower():
                    matched_pages.append(f"[Page {idx}]\n{txt}")
                    if sum(len(x) for x in matched_pages) >= max_chars:
                        break
            chosen = matched_pages if matched_pages else fallback_pages
            combined = "\n\n".join(chosen)[:max_chars]
            return {
                "ok": True,
                "path": str(p),
                "total_pages": len(reader.pages),
                "matched_query": bool(matched_pages),
                "content": combined,
            }

        raw_text = p.read_text(encoding="utf-8", errors="replace")
        if q and q in raw_text.lower():
            idx = raw_text.lower().find(q)
            start = max(0, idx - 400)
            excerpt = raw_text[start : start + max_chars]
            return {"ok": True, "path": str(p), "matched_query": True, "content": excerpt}
        return {"ok": True, "path": str(p), "matched_query": False, "content": raw_text[:max_chars]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _fetch_topic_reference(topic: str) -> str:
    """Fetch a clear factual summary for `topic` via Wikipedia REST/Search API."""
    clean = topic.strip()
    if not clean:
        return ""
    headers = {"User-Agent": "SRASTI-StudyMode/1.0"}
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            r1 = client.get(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(clean.replace(' ', '_'))}",
                headers=headers,
            )
            if r1.status_code == 200:
                d1 = r1.json()
                if d1.get("extract") and d1.get("type") != "disambiguation":
                    return str(d1["extract"]).strip()

            sr = client.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": clean, "srlimit": 3, "format": "json"},
                headers=headers,
            )
            if sr.status_code == 200:
                for hit in sr.json().get("query", {}).get("search", []):
                    title = str(hit.get("title", ""))
                    if not title:
                        continue
                    r2 = client.get(
                        f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'))}",
                        headers=headers,
                    )
                    if r2.status_code == 200:
                        d2 = r2.json()
                        if d2.get("extract") and d2.get("type") != "disambiguation":
                            return str(d2["extract"]).strip()
    except Exception:
        pass
    return ""


def explain_study_topic_offline(topic: str, book_path: str | None = None) -> dict[str, Any]:
    """Provide a structured Study Mode breakdown when no cloud LLM key is active."""
    clean = re.sub(r"^(?:explain|teach me|study|about)\s+", "", topic.strip(), flags=re.IGNORECASE).strip()
    if not clean:
        return {"ok": False, "error": "Please mention a topic to study (e.g., Thermodynamics)."}

    book_excerpt = ""
    if book_path:
        book_res = search_book_or_notes(book_path, clean, max_chars=2400)
        if book_res.get("ok") and book_res.get("content"):
            book_excerpt = book_res["content"]

    ref = _fetch_topic_reference(clean)
    if not book_excerpt and not ref:
        return {
            "ok": False,
            "error": f"'{clean}' ke liye reference text nahi mila. Koi PDF/notes file path dein ya Settings mein Gemini key add karein.",
        }

    parts = [f"Study Mode — {clean.title()}"]
    if ref:
        parts.append(f"Core Concept:\n{ref[:900]}")
    if book_excerpt:
        parts.append(f"From Your Book/Notes ({Path(book_path).name if book_path else 'file'}):\n{book_excerpt[:900]}")
    parts.append(
        "Quick Revision Tip: Is concept ke main definitions, formulas/laws aur 1 real-life example ko apne words mein summarize karo — chaho toh main is par 2 practice questions poochhoon?"
    )
    return {"ok": True, "topic": clean, "explanation": "\n\n".join(parts)}
