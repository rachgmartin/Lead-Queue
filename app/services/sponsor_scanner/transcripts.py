from __future__ import annotations

import html
import json
import os
import re
import ssl
import urllib.parse
import urllib.request
from pathlib import Path


def get_transcript_text(video_id: str | None) -> str:
    if not video_id:
        return ""
    package_text = _get_transcript_with_package(video_id)
    if package_text:
        return package_text
    return _get_transcript_from_caption_tracks(video_id)


def _get_transcript_with_package(video_id: str) -> str:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        try:
            transcript = YouTubeTranscriptApi().fetch(video_id, languages=["en"])
        except Exception:
            transcript = YouTubeTranscriptApi.get_transcript(video_id, languages=["en"])
    except Exception:
        return ""
    return " ".join(_transcript_item_text(item) for item in transcript)


def _transcript_item_text(item: object) -> str:
    if isinstance(item, dict):
        return str(item.get("text", ""))
    return str(getattr(item, "text", ""))


def _get_transcript_from_caption_tracks(video_id: str) -> str:
    try:
        request = urllib.request.Request(
            f"https://www.youtube.com/watch?v={urllib.parse.quote(video_id)}",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(request, timeout=8, context=_ssl_context()) as response:
            page_text = response.read().decode("utf-8", errors="ignore")
    except Exception:
        return ""

    tracks = _caption_tracks_from_page(page_text)
    if not tracks:
        return ""
    english_track = next(
        (
            track
            for track in tracks
            if track.get("languageCode", "").startswith("en") or "English" in track.get("name", {}).get("simpleText", "")
        ),
        tracks[0],
    )
    base_url = english_track.get("baseUrl")
    if not base_url:
        return ""
    try:
        with urllib.request.urlopen(base_url, timeout=8, context=_ssl_context()) as response:
            transcript_xml = response.read().decode("utf-8", errors="ignore")
    except Exception:
        return ""
    chunks = re.findall(r"<text[^>]*>(.*?)</text>", transcript_xml)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", chunk)) for chunk in chunks)


def _caption_tracks_from_page(page_text: str) -> list[dict]:
    marker = '"captionTracks":'
    start = page_text.find(marker)
    if start == -1:
        return []
    start += len(marker)
    end_candidates = [
        page_text.find(',"audioTracks"', start),
        page_text.find(',"translationLanguages"', start),
        page_text.find('}]},"captions"', start),
    ]
    end = min(candidate for candidate in end_candidates if candidate != -1) if any(candidate != -1 for candidate in end_candidates) else -1
    raw_tracks = page_text[start:end] if end != -1 else ""
    if not raw_tracks:
        match = re.search(r'"captionTracks":(\[.*?\])', page_text)
        raw_tracks = match.group(1) if match else ""
    if not raw_tracks:
        return []
    try:
        return json.loads(raw_tracks)
    except json.JSONDecodeError:
        try:
            return json.loads(raw_tracks.replace(r"\u0026", "&"))
        except json.JSONDecodeError:
            return []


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
