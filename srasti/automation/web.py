"""Web search and page summarization utilities for SRASTI."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}


def _clean_ddg_url(href: str) -> str:
    if "uddg=" in href:
        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    if href.startswith("//"):
        return "https:" + href
    return href


def search_web(query: str, max_results: int = 5) -> dict[str, Any]:
    """Search the web via DuckDuckGo HTML endpoint without requiring an API key."""
    clean_q = query.strip()
    if not clean_q:
        return {"ok": False, "error": "Empty search query."}
    try:
        with httpx.Client(headers=HEADERS, timeout=12.0, follow_redirects=True) as client:
            resp = client.post("https://html.duckduckgo.com/html/", data={"q": clean_q})
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        results: list[dict[str, str]] = []
        for item in soup.select(".result"):
            a_tag = item.select_one(".result__a")
            snippet_tag = item.select_one(".result__snippet")
            if not a_tag:
                continue
            title = a_tag.get_text(" ", strip=True)
            url = _clean_ddg_url(a_tag.get("href", ""))
            snippet = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
            if title and url:
                results.append({"title": title, "url": url, "snippet": snippet})
            if len(results) >= max_results:
                break
        return {"ok": True, "query": clean_q, "results": results}
    except Exception as exc:
        return {"ok": False, "query": clean_q, "error": str(exc), "results": []}


def fetch_webpage_text(url: str, max_chars: int = 6000) -> dict[str, Any]:
    """Fetch and extract readable text from a public URL."""
    target = url.strip()
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    try:
        with httpx.Client(headers=HEADERS, timeout=15.0, follow_redirects=True) as client:
            resp = client.get(target)
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg", "header", "footer", "nav"]):
            tag.decompose()
        title = soup.title.get_text(strip=True) if soup.title else target
        text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
        return {
            "ok": True,
            "url": str(resp.url),
            "title": title,
            "content": text[:max_chars],
            "truncated": len(text) > max_chars,
        }
    except Exception as exc:
        return {"ok": False, "url": target, "error": str(exc)}
