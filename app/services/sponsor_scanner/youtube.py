from __future__ import annotations

import re
import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app.config import settings
from app.services.sponsor_scanner.models import CreatorInput, SourceVideo


YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"


async def fetch_recent_videos(creator: CreatorInput) -> list[SourceVideo]:
    if not settings.youtube_api_key:
        return []

    channel_id = await _resolve_channel_id(creator)
    if not channel_id:
        return []

    params = {
        "part": "snippet",
        "channelId": channel_id,
        "maxResults": settings.youtube_max_videos_per_channel,
        "order": "date",
        "type": "video",
        "key": settings.youtube_api_key,
    }
    payload = await _get_json(f"{YOUTUBE_API_BASE}/search", params)

    videos: list[SourceVideo] = []
    for item in payload.get("items", []):
        video_id = item.get("id", {}).get("videoId")
        snippet = item.get("snippet", {})
        if not video_id:
            continue
        videos.append(
            SourceVideo(
                title=snippet.get("title") or "Untitled YouTube video",
                url=f"https://www.youtube.com/watch?v={video_id}",
                published_date=(snippet.get("publishedAt") or "")[:10],
                video_id=video_id,
                description=snippet.get("description") or "",
            )
        )
    return videos


async def _resolve_channel_id(creator: CreatorInput) -> str | None:
    direct = _extract_channel_id(creator.youtube_channel_url)
    if direct:
        return direct

    handle = _extract_handle(creator.youtube_channel_url)
    if handle:
        channel = await _channel_by_handle(handle)
        if channel:
            return channel

    return await _search_channel(creator.creator_show_name)


def _extract_channel_id(url: str) -> str | None:
    match = re.search(r"/channel/([A-Za-z0-9_-]+)", url or "")
    return match.group(1) if match else None


def _extract_handle(url: str) -> str | None:
    match = re.search(r"/@([A-Za-z0-9_.-]+)", url or "")
    return f"@{match.group(1)}" if match else None


async def _channel_by_handle(handle: str) -> str | None:
    params = {"part": "id", "forHandle": handle, "key": settings.youtube_api_key}
    try:
        payload = await _get_json(f"{YOUTUBE_API_BASE}/channels", params)
    except urllib.error.HTTPError:
        return None
    items = payload.get("items", [])
    return items[0].get("id") if items else None


async def _search_channel(name: str) -> str | None:
    params = {
        "part": "snippet",
        "q": name,
        "type": "channel",
        "maxResults": 1,
        "key": settings.youtube_api_key,
    }
    payload = await _get_json(f"{YOUTUBE_API_BASE}/search", params)
    items = payload.get("items", [])
    return items[0].get("snippet", {}).get("channelId") if items else None


def extract_video_id(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.netloc.endswith("youtu.be"):
        return parsed.path.strip("/") or None
    query_id = parse_qs(parsed.query).get("v", [None])[0]
    if query_id:
        return query_id
    match = re.search(r"/(?:shorts|embed)/([A-Za-z0-9_-]+)", parsed.path)
    return match.group(1) if match else None


async def _get_json(url: str, params: dict) -> dict:
    import asyncio

    return await asyncio.to_thread(_get_json_sync, url, params)


def _get_json_sync(url: str, params: dict) -> dict:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": "SponsorSignalScannerMVP/0.1"})
    with urllib.request.urlopen(request, timeout=settings.http_timeout_seconds, context=_ssl_context()) as response:
        return json.loads(response.read().decode("utf-8"))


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
