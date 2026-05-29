from __future__ import annotations

import asyncio
import json
import os
import re
import ssl
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from app.config import settings

from .models import Creator, SponsorFinding
from .detector import categorize_sponsor, detect_sponsor_mentions
from .transcripts import get_transcript_text

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"

# Common sponsor patterns in video descriptions
SPONSOR_PATTERNS = [
    r"(?:sponsored by|brought to you by|thanks to)\s+([A-Z][A-Za-z0-9\s&]+?)(?:\s+for|\s+at|\s*[,.\n!])",
    r"(?:check out|visit|go to)\s+([A-Z][A-Za-z0-9]+)\.com",
    r"(?:use code|promo code|coupon code)\s+['\"]?(\w+)['\"]?\s+(?:at|for)\s+([A-Z][A-Za-z0-9]+)",
    r"([A-Z][A-Za-z0-9]+)\.com/([A-Za-z0-9_-]+)",
]

# Known sponsor brand patterns for better detection
KNOWN_BRANDS = {
    "NordVPN": "VPN / Privacy",
    "ExpressVPN": "VPN / Privacy",
    "Surfshark": "VPN / Privacy",
    "Incogni": "VPN / Privacy",
    "DeleteMe": "VPN / Privacy",
    "Ground News": "News / Media",
    "Nebula": "Streaming / Education",
    "CuriosityStream": "Streaming / Education",
    "Brilliant": "Education / Learning",
    "Skillshare": "Education / Learning",
    "MasterClass": "Education / Learning",
    "Squarespace": "Web / Business",
    "Shopify": "Web / Business",
    "Wix": "Web / Business",
    "HelloFresh": "Food / Meal Kit",
    "Factor": "Food / Meal Kit",
    "AG1": "Health / Supplements",
    "Athletic Greens": "Health / Supplements",
    "BetterHelp": "Health / Wellness",
    "Calm": "Health / Wellness",
    "Headspace": "Health / Wellness",
    "Rocket Money": "Finance / App",
    "Mint Mobile": "Telecom",
    "Raycon": "Consumer Electronics",
    "Ridge Wallet": "Consumer Products",
    "Manscaped": "Personal Care",
    "Dollar Shave Club": "Personal Care",
    "Helix Sleep": "Home / Sleep",
    "SimpliSafe": "Home / Security",
    "Opera GX": "Software / Gaming",
    "GamerSupps": "Gaming / Energy",
    "Magic Spoon": "Food / Cereal",
    "Cash App": "Finance / App",
    "Aura": "Security / Identity",
}


def _youtube_api_get(endpoint: str, params: dict[str, Any]) -> dict[str, Any] | None:
    """Make a synchronous GET request to YouTube API."""
    query = urllib.parse.urlencode(params)
    url = f"{YOUTUBE_API_BASE}/{endpoint}?{query}"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=settings.http_timeout_seconds, context=_ssl_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _ssl_context() -> ssl.SSLContext:
    cert_candidates = [
        os.getenv("SSL_CERT_FILE", ""),
        "/etc/ssl/cert.pem",
        "/opt/homebrew/etc/ca-certificates/cert.pem",
        "/opt/homebrew/etc/openssl@3/cert.pem",
    ]
    for cert_path in cert_candidates:
        if cert_path and Path(cert_path).exists():
            return ssl.create_default_context(cafile=cert_path)
    return ssl.create_default_context()


async def scan_creators(creators: list[Creator]) -> list[SponsorFinding]:
    """Scan creators for sponsor signals using YouTube API."""
    findings: list[SponsorFinding] = []

    if not settings.youtube_api_key:
        # Fall back to curated data when no API key
        return _findings_from_curated_data(creators)

    for creator in creators:
        creator_findings = await asyncio.to_thread(_scan_single_creator_sync, creator)
        findings.extend(creator_findings)

    # Also include curated sponsor data
    findings.extend(_findings_from_curated_data(creators))

    # Deduplicate by brand + creator
    seen = set()
    unique_findings = []
    for f in findings:
        key = (f.detected_brand.lower(), f.scanned_creator_show.lower())
        if key not in seen:
            seen.add(key)
            unique_findings.append(f)

    # Sort by priority score descending
    unique_findings.sort(key=lambda f: f.brand_priority_score, reverse=True)
    return unique_findings


def _scan_single_creator_sync(creator: Creator) -> list[SponsorFinding]:
    """Scan a single creator's recent videos for sponsor mentions (synchronous)."""
    findings: list[SponsorFinding] = []

    channel_id = _resolve_channel_id(creator)
    if not channel_id:
        return findings

    videos = _fetch_recent_videos(channel_id)

    for video in videos:
        video_findings = _extract_sponsors_from_video(video, creator)
        findings.extend(video_findings)

    return findings


def _resolve_channel_id(creator: Creator) -> str | None:
    """Resolve channel ID from URL or handle."""
    if creator.channel_id:
        return creator.channel_id

    if not creator.channel_url:
        return None

    # Extract handle or channel ID from URL
    url = creator.channel_url
    if "/@" in url:
        handle = url.split("/@")[1].split("/")[0].split("?")[0]
        return _lookup_channel_by_handle(handle)
    elif "/channel/" in url:
        return url.split("/channel/")[1].split("/")[0].split("?")[0]
    elif "/c/" in url:
        custom_name = url.split("/c/")[1].split("/")[0].split("?")[0]
        return _lookup_channel_by_handle(custom_name)

    return None


def _lookup_channel_by_handle(handle: str) -> str | None:
    """Look up channel ID by handle using YouTube API."""
    params = {
        "key": settings.youtube_api_key,
        "forHandle": handle,
        "part": "id",
    }
    data = _youtube_api_get("channels", params)
    if data:
        items = data.get("items", [])
        if items:
            return items[0]["id"]
    return None


def _fetch_recent_videos(channel_id: str) -> list[dict[str, Any]]:
    """Fetch recent videos from a channel."""
    videos: list[dict[str, Any]] = []
    max_videos = settings.youtube_max_videos_per_channel

    # First get uploads playlist ID
    params = {
        "key": settings.youtube_api_key,
        "id": channel_id,
        "part": "contentDetails",
    }
    data = _youtube_api_get("channels", params)
    if not data:
        return videos

    items = data.get("items", [])
    if not items:
        return videos

    try:
        uploads_playlist = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    except KeyError:
        return videos

    # Get recent videos from uploads playlist
    params = {
        "key": settings.youtube_api_key,
        "playlistId": uploads_playlist,
        "part": "snippet",
        "maxResults": max_videos,
    }
    data = _youtube_api_get("playlistItems", params)
    if not data:
        return videos

    try:
        video_ids = [item["snippet"]["resourceId"]["videoId"] for item in data.get("items", [])]
    except KeyError:
        return videos

    if not video_ids:
        return videos

    # Get full video details including description
    params = {
        "key": settings.youtube_api_key,
        "id": ",".join(video_ids),
        "part": "snippet",
    }
    data = _youtube_api_get("videos", params)
    if data:
        videos = data.get("items", [])

    return videos


def _extract_sponsors_from_video(video: dict[str, Any], creator: Creator) -> list[SponsorFinding]:
    """Extract sponsor mentions from a video's description and transcript when available."""
    findings: list[SponsorFinding] = []
    snippet = video.get("snippet", {})
    description = snippet.get("description", "")
    title = snippet.get("title", "")
    video_id = video.get("id", "")
    published_at = snippet.get("publishedAt", "")[:10]
    transcript = get_transcript_text(video_id)
    scan_text = " ".join([title, description, transcript]).strip()
    scan_lower = scan_text.lower()
    seen_brands: set[str] = set()

    for mention in detect_sponsor_mentions(scan_text):
        brand = mention["brand"]
        category = KNOWN_BRANDS.get(brand, categorize_sponsor(brand, mention["snippet"]))
        priority_score = _calculate_priority_score(creator, category)
        seen_brands.add(brand.lower())
        findings.append(
            SponsorFinding(
                detected_brand=brand,
                sponsor_category=category,
                scanned_creator_show=creator.name,
                brand_priority_score=priority_score,
                recommended_package_fit=_recommend_package(priority_score),
                why_pursue_this_brand=_generate_why_pursue(brand, creator, category),
                suggested_next_action=_suggest_action(priority_score),
                source_video_title=title,
                source_video_url=f"https://www.youtube.com/watch?v={video_id}",
                published_date=published_at,
                sponsor_context_snippet=mention["snippet"],
                promo_code_or_url=mention["promo_or_url"],
            )
        )

    # Check for known brands in the combined text as a fallback.
    for brand, category in KNOWN_BRANDS.items():
        if brand.lower() in seen_brands:
            continue
        brand_lower = brand.lower()

        if brand_lower in scan_lower or brand_lower.replace(" ", "") in scan_lower:
            # Find context snippet
            snippet_text = _extract_context_snippet(scan_text, brand)
            promo = _extract_promo_code(scan_text, brand)

            priority_score = _calculate_priority_score(creator, category)

            findings.append(
                SponsorFinding(
                    detected_brand=brand,
                    sponsor_category=category,
                    scanned_creator_show=creator.name,
                    brand_priority_score=priority_score,
                    recommended_package_fit=_recommend_package(priority_score),
                    why_pursue_this_brand=_generate_why_pursue(brand, creator, category),
                    suggested_next_action=_suggest_action(priority_score),
                    source_video_title=title,
                    source_video_url=f"https://www.youtube.com/watch?v={video_id}",
                    published_date=published_at,
                    sponsor_context_snippet=snippet_text,
                    promo_code_or_url=promo,
                )
            )

    # Also try regex patterns for unknown brands.
    for pattern in SPONSOR_PATTERNS:
        matches = re.finditer(pattern, scan_text, re.IGNORECASE)
        for match in matches:
            brand = match.group(1).strip()
            if len(brand) < 3 or len(brand) > 30:
                continue
            if brand.lower() in [b.lower() for b in KNOWN_BRANDS]:
                continue  # Already handled
            if brand.lower() in seen_brands:
                continue

            priority_score = _calculate_priority_score(creator, "Other / Needs Review")
            findings.append(
                SponsorFinding(
                    detected_brand=brand,
                    sponsor_category="Other / Needs Review",
                    scanned_creator_show=creator.name,
                    brand_priority_score=priority_score,
                    recommended_package_fit=_recommend_package(priority_score),
                    why_pursue_this_brand=f"Detected sponsor mention in {creator.name}'s video. Needs category review.",
                    suggested_next_action="Human review: validate brand and categorize before outreach.",
                    source_video_title=title,
                    source_video_url=f"https://www.youtube.com/watch?v={video_id}",
                    published_date=published_at,
                    sponsor_context_snippet=match.group(0)[:200],
                    promo_code_or_url="",
                )
            )

    return findings


def _extract_context_snippet(description: str, brand: str) -> str:
    """Extract a context snippet around the brand mention."""
    lower_desc = description.lower()
    brand_lower = brand.lower()
    idx = lower_desc.find(brand_lower)
    if idx == -1:
        idx = lower_desc.find(brand_lower.replace(" ", ""))
    if idx == -1:
        return ""

    start = max(0, idx - 50)
    end = min(len(description), idx + len(brand) + 100)
    snippet = description[start:end].replace("\n", " ").strip()
    if start > 0:
        snippet = "..." + snippet
    if end < len(description):
        snippet = snippet + "..."
    return snippet


def _extract_promo_code(description: str, brand: str) -> str:
    """Try to extract promo code or URL for the brand."""
    brand_lower = brand.lower().replace(" ", "")

    # Look for brand.com/code or brand.com/creator patterns
    url_pattern = rf"{brand_lower}\.com/([A-Za-z0-9_-]+)"
    match = re.search(url_pattern, description, re.IGNORECASE)
    if match:
        return f"{brand_lower}.com/{match.group(1)}"

    # Look for "code X" near brand mention
    code_pattern = rf"(?:code|promo)\s+['\"]?([A-Za-z0-9]+)['\"]?"
    idx = description.lower().find(brand_lower)
    if idx != -1:
        nearby = description[max(0, idx - 100) : idx + 200]
        match = re.search(code_pattern, nearby, re.IGNORECASE)
        if match:
            return f"code: {match.group(1)}"

    return ""


def _calculate_priority_score(creator: Creator, category: str) -> int:
    """Calculate brand priority score based on creator scores and category."""
    base_score = (
        creator.format_similarity_score + creator.audience_similarity_score + creator.sponsor_relevance_score
    )

    # Boost for high-priority categories
    category_boost = 0
    if category in ("VPN / Privacy", "News / Media", "Finance / App"):
        category_boost = 2
    elif category in ("Education / Learning", "Web / Business"):
        category_boost = 1

    # Boost for high-priority creators
    priority_boost = 0
    if creator.priority == "High":
        priority_boost = 2
    elif creator.priority == "Medium":
        priority_boost = 1

    return base_score + category_boost + priority_boost


def _recommend_package(score: int) -> str:
    """Recommend package fit based on priority score."""
    if score >= 14:
        return "Full DeFranco Media package"
    elif score >= 11:
        return "PDS + Morning Deep Dive"
    elif score >= 8:
        return "Single show sponsorship"
    else:
        return "Watchlist for future outreach"


def _generate_why_pursue(brand: str, creator: Creator, category: str) -> str:
    """Generate explanation for why to pursue this brand."""
    return (
        f"{brand} is sponsoring {creator.name}, a {creator.content_category or 'content'} creator/show "
        f"with {creator.audience_overlap.lower() if creator.audience_overlap else 'relevant'} audience overlap. "
        f"Category: {category}. {creator.notes}" if creator.notes else f"Category: {category}."
    )


def _suggest_action(score: int) -> str:
    """Suggest next action based on priority score."""
    if score >= 14:
        return "Priority outreach: research contact and prepare pitch deck."
    elif score >= 11:
        return "Add to active pipeline and schedule outreach within 2 weeks."
    elif score >= 8:
        return "Human review: validate fit and add to watchlist."
    else:
        return "Low priority: monitor for increased activity before outreach."


def _findings_from_curated_data(creators: list[Creator]) -> list[SponsorFinding]:
    """Generate findings from curated known sponsors in creator data."""
    findings: list[SponsorFinding] = []

    for creator in creators:
        for brand in creator.known_sponsors:
            brand = brand.strip()
            if not brand:
                continue

            category = KNOWN_BRANDS.get(brand, "Other / Needs Review")
            priority_score = _calculate_priority_score(creator, category)

            findings.append(
                SponsorFinding(
                    detected_brand=brand,
                    sponsor_category=category,
                    scanned_creator_show=creator.name,
                    brand_priority_score=priority_score,
                    recommended_package_fit=_recommend_package(priority_score),
                    why_pursue_this_brand=_generate_why_pursue(brand, creator, category),
                    suggested_next_action="Human review: validate current sponsorship status before outreach.",
                    source_video_title="Curated sponsor data",
                    source_video_url=creator.channel_url or "",
                    published_date="",
                    sponsor_context_snippet=f"Known/recent sponsor from curated input. {creator.notes}",
                    promo_code_or_url="",
                )
            )

    return findings
