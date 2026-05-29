from __future__ import annotations

import asyncio
import re
from typing import Any

from bs4 import BeautifulSoup

from app.config import settings


SIGNAL_KEYWORDS = {
    "agency": ["agency", "media buying", "influencer marketing", "creator marketing", "performance marketing"],
    "pr": ["public relations", "earned media", "communications firm", "press release", "media relations"],
    "brand": ["shop", "store", "product", "consumer", "dtc", "subscription", "apparel", "wellness"],
    "budget": ["campaign", "paid media", "sponsorship", "advertising", "partners", "brand partnerships"],
    "categories": ["dtc", "consumer", "entertainment", "tech", "finance", "wellness", "lifestyle", "news", "creator"],
}


async def enrich_website(website: str | None) -> dict[str, Any]:
    if not website or not settings.website_enrichment_enabled:
        return {
            "description": None,
            "signals": [],
            "verticals": [],
            "source": "placeholder",
            "notes": "Website fetch disabled or no website provided; enrichment used intake notes only.",
        }

    try:
        response = await asyncio.wait_for(_fetch_website(website), timeout=settings.http_timeout_seconds)
    except Exception as exc:  # noqa: BLE001 - surface a simple enrichment failure for review.
        return {
            "description": None,
            "signals": [],
            "verticals": [],
            "source": "website",
            "error": str(exc),
            "notes": "Website fetch failed; classification fell back to submitted notes and URL.",
        }

    soup = BeautifulSoup(response.text, "html.parser")
    title = _text(soup.find("title"))
    meta_description = _meta(soup, "description")
    og_description = _meta(soup, "og:description")
    body_text = _visible_text(soup)
    combined = " ".join(filter(None, [title, meta_description, og_description, body_text[:5000]]))

    return {
        "title": title,
        "description": meta_description or og_description or _first_sentence(body_text),
        "signals": extract_signals(combined),
        "verticals": extract_verticals(combined),
        "source": "website",
        "fetched_url": str(response.url),
    }


async def _fetch_website(website: str) -> Any:
    import httpx

    timeout = httpx.Timeout(settings.http_timeout_seconds, connect=min(2.0, settings.http_timeout_seconds))
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        response = await client.get(website, headers={"User-Agent": "ISYLeadQueueMVP/0.1"})
        response.raise_for_status()
        return response


def extract_signals(text: str | None) -> list[str]:
    haystack = (text or "").lower()
    signals: list[str] = []
    for group, keywords in SIGNAL_KEYWORDS.items():
        for keyword in keywords:
            if keyword in haystack:
                signals.append(f"{group}:{keyword}")
    return sorted(set(signals))


def extract_verticals(text: str | None) -> list[str]:
    haystack = (text or "").lower()
    verticals = [keyword for keyword in SIGNAL_KEYWORDS["categories"] if keyword in haystack]
    return sorted(set(verticals))


def _text(node: Any) -> str | None:
    if not node:
        return None
    value = node.get_text(" ", strip=True)
    return value or None


def _meta(soup: BeautifulSoup, key: str) -> str | None:
    node = soup.find("meta", attrs={"name": key}) or soup.find("meta", attrs={"property": key})
    if not node:
        return None
    content = node.get("content")
    return content.strip() if content else None


def _visible_text(soup: BeautifulSoup) -> str:
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.extract()
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)


def _first_sentence(text: str | None) -> str | None:
    if not text:
        return None
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return parts[0][:280] if parts else None
