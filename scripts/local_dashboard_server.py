from __future__ import annotations

import csv
import html
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


ROOT = Path(__file__).resolve().parents[1]
TARGET_SHOWS_CSV = ROOT / "data" / "target_shows.csv"
LEGACY_DATA_CSV = ROOT / "data" / "sponsor_scanner_creators.csv"
OUTPUT_DIR = ROOT / "outputs"
SAVED_FINDINGS_PATH = OUTPUT_DIR / "sponsor_findings_store.json"
FINDINGS: list[dict] = []
CONTACTS: list[dict] = []
LAST_OUTPUT_NAME = ""
LAST_SCAN_MODE = "Not scanned yet"
YOUTUBE_SCAN_STATS = {"creators": 0, "channels": 0, "videos": 0, "transcripts": 0, "matches": 0, "errors": []}
YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
UI_VERSION = "2026-05-21-transcript-scan"
SPONSOR_PHRASES = [
    "sponsored by",
    "this episode is sponsored",
    "this video is sponsored",
    "this show is sponsored",
    "today's sponsor",
    "sponsor of today",
    "support for this",
    "thanks to",
    "thanks again to",
    "brought to you by",
    "partnered with",
    "our partner",
    "use code",
    "promo code",
    "coupon code",
    "get started",
    "get started at",
    "check out",
    "visit",
    "go to",
    "link below",
    "link in description",
    "link in the description",
]
EXPLICIT_SPONSOR_PHRASES = [
    "sponsored by",
    "this episode is sponsored",
    "this video is sponsored",
    "this show is sponsored",
    "today's sponsor",
    "sponsor of today",
    "support for this",
    "thanks to",
    "thanks again to",
    "brought to you by",
    "partnered with",
    "our partner",
]
CTA_SPONSOR_PHRASES = ["use code", "promo code", "coupon code", "get started", "check out", "visit", "go to"]
URL_RE = re.compile(r"(https?://[^\s)]+|[a-zA-Z0-9-]+\.(?:com|co|io|ai|tv|gg|net|org|fm|me)/?[^\s)]*)")
PROMO_RE = re.compile(r"(?:code|promo code|coupon code|use code)\s+([A-Z0-9][A-Z0-9_-]{2,20})", re.IGNORECASE)
BRAND_PATTERNS = [
    re.compile(r"(?:sponsored by|brought to you by|thanks to|thanks again to|partnered with|our partner)\s+([A-Z][A-Za-z0-9&'. -]{2,50})"),
    re.compile(r"(?:this episode is sponsored by|this video is sponsored by|this show is sponsored by)\s+([A-Z][A-Za-z0-9&'. -]{2,50})"),
    re.compile(r"(?:support for this(?: episode| video| show)? comes from)\s+([A-Z][A-Za-z0-9&'. -]{2,50})"),
    re.compile(r"(?:today's sponsor|sponsor of today)\s+(?:is|:)?\s*([A-Z][A-Za-z0-9&'. -]{2,50})"),
]
KNOWN_SPONSOR_BRANDS = [
    "AG1",
    "Athletic Greens",
    "Aura",
    "BetterHelp",
    "Brilliant",
    "Cash App",
    "Coinbase",
    "CuriosityStream",
    "DeleteMe",
    "ExpressVPN",
    "Factor",
    "Ground News",
    "HelloFresh",
    "Helix Sleep",
    "Incogni",
    "Magic Spoon",
    "Manscaped",
    "MasterClass",
    "Mint Mobile",
    "Nebula",
    "NordVPN",
    "Opera GX",
    "PrizePicks",
    "Rocket Money",
    "Shopify",
    "SimpliSafe",
    "Squarespace",
    "Surfshark",
]
IGNORE_DOMAINS = {
    "amazon.com",
    "apple.com",
    "bit.ly",
    "discord.gg",
    "facebook.com",
    "goo.gl",
    "google.com",
    "instagram.com",
    "itunes.apple.com",
    "linktr.ee",
    "linkedin.com",
    "patreon.com",
    "reddit.com",
    "shopify.com",
    "spotify.com",
    "tiktok.com",
    "twitter.com",
    "wikipedia.org",
    "x.com",
    "youtu.be",
    "youtube.com",
}
IGNORED_BRANDS = {
    "Amazon",
    "Apple",
    "Discord",
    "Facebook",
    "Google",
    "Instagram",
    "Linktr",
    "Linkedin",
    "Patreon",
    "Reddit",
    "Shopify",
    "Sites",
    "Spotify",
    "Support",
    "Tiktok",
    "Twitter",
    "Wikipedia",
    "Youtube",
    "Kgs",
}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def page(title: str, body: str) -> bytes:
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{esc(title)}</title>
    <link rel="stylesheet" href="/static/styles.css?v={UI_VERSION}" />
  </head>
  <body class="ui-refresh">{body}</body>
</html>""".encode("utf-8")


def read_creators() -> list[dict]:
    csv_path = TARGET_SHOWS_CSV if TARGET_SHOWS_CSV.exists() else LEGACY_DATA_CSV
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def int_score(row: dict, key: str) -> int:
    try:
        return max(1, min(5, int(float(row.get(key, "3")))))
    except ValueError:
        return 3


def category_for(brand: str, context: str) -> str:
    text = f"{brand} {context}".lower()
    buckets = {
        "Tech / SaaS": ["ground news", "nordvpn", "expressvpn", "aura", "incogni", "deleteme", "opera", "squarespace", "shopify"],
        "Consumer / DTC": ["hellofresh", "magic spoon", "helix", "mint mobile", "manscaped", "gamersupps"],
        "Finance": ["rocket money", "cash app", "prizepicks"],
        "Health / Wellness": ["betterhelp"],
        "Creator / Media": ["nebula", "curiositystream", "masterclass", "brilliant"],
    }
    for category, needles in buckets.items():
        if any(needle in text for needle in needles):
            return category
    return "Other / Needs Review"


def load_env() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if not os.environ.get(key.strip()):
            os.environ[key.strip()] = value.strip().strip("'\"")


def youtube_api_key() -> str:
    load_env()
    return os.getenv("YOUTUBE_API_KEY", "").strip()


def max_videos_per_channel() -> int:
    try:
        return max(1, min(10, int(os.getenv("YOUTUBE_MAX_VIDEOS_PER_CHANNEL", "2"))))
    except ValueError:
        return 2


def transcript_videos_per_channel() -> int:
    try:
        return max(0, min(max_videos_per_channel(), int(os.getenv("YOUTUBE_TRANSCRIPT_VIDEOS_PER_CHANNEL", "1"))))
    except ValueError:
        return 1


def youtube_scan_workers() -> int:
    try:
        return max(1, min(12, int(os.getenv("YOUTUBE_SCAN_WORKERS", "6"))))
    except ValueError:
        return 6


def ssl_context() -> ssl.SSLContext:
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


def open_url(request_or_url: object, timeout: int = 5):
    return urllib.request.urlopen(request_or_url, timeout=timeout, context=ssl_context())


def package_fit(row: dict, category: str) -> str:
    text = " ".join([row.get("Content Category", ""), row.get("Audience Overlap Guess", ""), category]).lower()
    if int_score(row, "Format Similarity Score 1-5") >= 4 and int_score(row, "Audience Similarity Score 1-5") >= 4:
        return "Full DeFranco Media package"
    if any(word in text for word in ["news", "politics", "current events", "finance", "tech"]):
        return "Philip DeFranco Show"
    if any(word in text for word in ["culture", "comedy", "creator", "internet"]):
        return "Crashing Out"
    if any(word in text for word in ["faith", "wellness", "values", "community"]):
        return "In Good Faith"
    return "Daily Dip newsletter"


def scan_sponsors() -> list[dict]:
    global LAST_SCAN_MODE
    has_key = bool(youtube_api_key())
    live_rows = scan_youtube_sponsors()
    stats = YOUTUBE_SCAN_STATS
    error_note = youtube_error_note(stats)
    seed_rows = scan_curated_sponsors(start_index=len(live_rows) + 1)
    if live_rows:
        LAST_SCAN_MODE = (
            "YouTube sponsor verification scan "
            f"({len(live_rows)} verified live findings from {stats['videos']} recent videos across {stats['channels']} resolved channels; "
            f"transcripts found for {stats['transcripts']}; + {len(seed_rows)} curated seeds){error_note}"
        )
        return sorted(live_rows + seed_rows, key=lambda item: item["brand_priority_score"], reverse=True)
    if has_key:
        LAST_SCAN_MODE = (
            "YouTube API verification scan checked "
            f"{stats['videos']} recent videos from {stats['creators']} target shows "
            f"({stats['channels']} channels resolved); transcripts found for {stats['transcripts']}; "
            f"no live sponsor matches found, showing CSV fallback{error_note}"
        )
    else:
        LAST_SCAN_MODE = "CSV demo mode (no YOUTUBE_API_KEY configured); showing curated CSV seeds"
    return sorted(seed_rows, key=lambda item: item["brand_priority_score"], reverse=True)


def youtube_error_note(stats: dict) -> str:
    errors = stats.get("errors") or []
    if not errors:
        return ""
    unique = []
    for error in errors:
        if error not in unique:
            unique.append(error)
    return f". YouTube diagnostics: {'; '.join(unique[:3])}"


def scan_curated_sponsors(start_index: int = 1) -> list[dict]:
    draft = []
    for row in read_creators():
        sponsors = [item.strip() for item in (row.get("Known / Recent Sponsors") or "").replace(";", ",").split(",")]
        for sponsor in sponsors:
            if sponsor:
                draft.append((row, sponsor))

    counts = Counter(sponsor.lower().replace(" ", "") for _, sponsor in draft)
    rows = []
    for index, (row, sponsor) in enumerate(draft, start=start_index):
        context = " ".join([row.get("Notes", ""), row.get("Why Similar or Relevant to Phil", ""), row.get("Audience Overlap Guess", "")])
        category = category_for(sponsor, context)
        duplicate_count = counts[sponsor.lower().replace(" ", "")]
        score = (
            int_score(row, "Format Similarity Score 1-5")
            + int_score(row, "Audience Similarity Score 1-5")
            + int_score(row, "Sponsor Relevance Score 1-5")
            + min(3, max(0, duplicate_count - 1))
            + (2 if row.get("Priority", "").lower() == "high" else 1 if row.get("Priority", "").lower() == "medium" else 0)
        )
        rows.append(
            {
                "id": str(index),
                "scanned_creator_show": row.get("Creator / Show Name", ""),
                "source_video_title": "Curated sponsor seed",
                "source_video_url": row.get("YouTube Channel URL", ""),
                "published_date": "",
                "detected_brand": sponsor,
                "sponsor_context_snippet": f"Known/recent sponsor from curated input. {context}".strip(),
                "promo_code_or_url": "",
                "verification_confidence": "Curated",
                "verification_notes": "Known/recent sponsor supplied in target-show CSV.",
                "sponsor_category": category,
                "creator_similarity_score": int_score(row, "Format Similarity Score 1-5"),
                "audience_similarity_score": int_score(row, "Audience Similarity Score 1-5"),
                "sponsor_relevance_score": int_score(row, "Sponsor Relevance Score 1-5"),
                "brand_priority_score": max(1, min(20, score)),
                "recommended_package_fit": package_fit(row, category),
                "why_pursue_this_brand": f"{sponsor} is already sponsoring {row.get('Creator / Show Name', '')}. Category: {category}. Repeat signal count: {duplicate_count}.",
                "suggested_next_action": "Human review: validate fit and ownership before any outreach.",
                "status": "New",
                "scan_source": "Curated CSV seed",
            }
        )
    return rows


def scan_youtube_sponsors() -> list[dict]:
    global YOUTUBE_SCAN_STATS
    YOUTUBE_SCAN_STATS = {"creators": 0, "channels": 0, "videos": 0, "transcripts": 0, "matches": 0, "errors": []}
    key = youtube_api_key()
    if not key:
        return []

    rows = []
    creators = read_creators()
    YOUTUBE_SCAN_STATS["creators"] = len(creators)
    with ThreadPoolExecutor(max_workers=youtube_scan_workers()) as pool:
        futures = [pool.submit(scan_creator_youtube, creator, key) for creator in creators]
        for future in as_completed(futures):
            creator_rows, stats = future.result()
            rows.extend(creator_rows)
            for key_name in ("channels", "videos", "transcripts", "matches"):
                YOUTUBE_SCAN_STATS[key_name] += stats.get(key_name, 0)

    unique_rows = dedupe_findings(rows)
    for index, row in enumerate(unique_rows, start=1):
        row["id"] = str(index)
    return unique_rows


def scan_creator_youtube(creator: dict, key: str) -> tuple[list[dict], dict]:
    stats = {"channels": 0, "videos": 0, "transcripts": 0, "matches": 0}
    channel_id = resolve_channel_id(creator, key)
    if not channel_id:
        return [], stats

    stats["channels"] = 1
    videos = recent_videos_for_channel(creator, key, channel_id)
    stats["videos"] = len(videos)
    stats["transcripts"] = sum(1 for video in videos if video.get("has_transcript"))
    rows = []
    for video in videos:
        scan_text = " ".join([video["title"], video.get("description", "")])
        mentions = detect_mentions(scan_text)
        stats["matches"] += len(mentions)
        for mention in mentions:
            sponsor = mention["brand"]
            if is_creator_self_reference(sponsor, creator):
                continue
            context = mention["snippet"]
            category = category_for(sponsor, context)
            score = (
                int_score(creator, "Format Similarity Score 1-5")
                + int_score(creator, "Audience Similarity Score 1-5")
                + int_score(creator, "Sponsor Relevance Score 1-5")
                + (2 if creator.get("Priority", "").lower() == "high" else 1 if creator.get("Priority", "").lower() == "medium" else 0)
                + 2
            )
            rows.append(
                {
                    "id": "",
                    "scanned_creator_show": creator.get("Creator / Show Name", ""),
                    "source_video_title": video["title"],
                    "source_video_url": video["url"],
                    "published_date": video["published_date"],
                    "detected_brand": sponsor,
                    "sponsor_context_snippet": context,
                    "promo_code_or_url": mention["promo_or_url"],
                    "verification_confidence": mention.get("verification_confidence", "Needs Review"),
                    "verification_notes": mention.get("verification_notes", ""),
                    "sponsor_category": category,
                    "creator_similarity_score": int_score(creator, "Format Similarity Score 1-5"),
                    "audience_similarity_score": int_score(creator, "Audience Similarity Score 1-5"),
                    "sponsor_relevance_score": int_score(creator, "Sponsor Relevance Score 1-5"),
                    "brand_priority_score": max(1, min(20, score)),
                    "recommended_package_fit": package_fit(creator, category),
                    "why_pursue_this_brand": f"{sponsor} appeared in a recent {creator.get('Creator / Show Name', '')} video sponsor context. Category: {category}.",
                    "suggested_next_action": f"Human review: confirm sponsor read and check CRM ownership before outreach. Verification: {mention.get('verification_notes', 'sponsor evidence detected')}.",
                    "status": "New",
                    "scan_source": video["scan_source"],
                }
            )
    return rows, stats


def is_creator_self_reference(brand: str, creator: dict) -> bool:
    brand_key = normalize_key_part(brand)
    if not brand_key:
        return True
    aliases = {
        normalize_key_part(creator.get("Creator / Show Name", "")),
        normalize_key_part((creator.get("YouTube Channel URL", "").split("/@")[-1] if "/@" in creator.get("YouTube Channel URL", "") else "")),
    }
    alias_words = re.split(r"[^A-Za-z0-9]+", creator.get("Creator / Show Name", ""))
    aliases.update(normalize_key_part(word) for word in alias_words if len(word) >= 4)
    channel_url = creator.get("YouTube Channel URL", "").lower()
    if "kurzgesagt" in channel_url or "kurzgesagt" in normalize_key_part(creator.get("Creator / Show Name", "")):
        aliases.update({"kurzgesagt", "kgs", "nutshell"})
    return brand_key in {alias for alias in aliases if alias}


def recent_videos_for_creator(creator: dict, key: str) -> list[dict]:
    channel_id = resolve_channel_id(creator, key)
    if not channel_id:
        return []
    return recent_videos_for_channel(creator, key, channel_id)


def recent_videos_for_channel(creator: dict, key: str, channel_id: str) -> list[dict]:
    search_payload = youtube_get(
        "search",
        {
            "part": "snippet",
            "channelId": channel_id,
            "maxResults": str(max_videos_per_channel()),
            "order": "date",
            "type": "video",
            "key": key,
        },
        label=f"recent videos {creator.get('Creator / Show Name', '')}",
    )
    search_items = search_payload.get("items", [])
    video_ids = [item.get("id", {}).get("videoId") for item in search_items if item.get("id", {}).get("videoId")]
    if not video_ids:
        return []

    details_payload = youtube_get(
        "videos",
        {
            "part": "snippet",
            "id": ",".join(video_ids),
            "key": key,
        },
        label=f"video details {creator.get('Creator / Show Name', '')}",
    )
    detail_by_id = {item.get("id"): item for item in details_payload.get("items", []) if item.get("id")}

    videos = []
    for search_item in search_items:
        video_id = search_item.get("id", {}).get("videoId")
        if not video_id:
            continue
        item = detail_by_id.get(video_id, search_item)
        snippet = item.get("snippet", {})
        transcript = fetch_transcript(video_id) if len(videos) < transcript_videos_per_channel() else ""
        videos.append(
            {
                "title": snippet.get("title") or "Untitled YouTube video",
                "description": " ".join([snippet.get("description") or "", transcript]).strip(),
                "published_date": (snippet.get("publishedAt") or "")[:10],
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "video_id": video_id,
                "has_transcript": bool(transcript),
                "scan_source": "YouTube transcript + description" if transcript else "YouTube recent video description (transcript skipped in fast scan)",
            }
        )
    return videos


def fetch_transcript(video_id: str) -> str:
    package_transcript = fetch_transcript_with_package(video_id)
    if package_transcript:
        return package_transcript
    return fetch_transcript_from_caption_tracks(video_id)


def fetch_transcript_with_package(video_id: str) -> str:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        try:
            transcript = YouTubeTranscriptApi().fetch(video_id, languages=["en"])
        except Exception:
            transcript = YouTubeTranscriptApi.get_transcript(video_id, languages=["en"])
    except Exception:
        return ""
    return " ".join(transcript_item_text(item) for item in transcript)


def transcript_item_text(item: object) -> str:
    if isinstance(item, dict):
        return str(item.get("text", ""))
    return str(getattr(item, "text", ""))


def fetch_transcript_from_caption_tracks(video_id: str) -> str:
    try:
        request = urllib.request.Request(
            f"https://www.youtube.com/watch?v={urllib.parse.quote(video_id)}",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with open_url(request, timeout=5) as response:
            page_text = response.read().decode("utf-8", errors="ignore")
    except Exception:
        return ""

    tracks = caption_tracks_from_page(page_text)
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
        with open_url(base_url, timeout=5) as response:
            transcript_xml = response.read().decode("utf-8", errors="ignore")
    except Exception:
        return ""
    chunks = re.findall(r"<text[^>]*>(.*?)</text>", transcript_xml)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", chunk)) for chunk in chunks)


def caption_tracks_from_page(page_text: str) -> list[dict]:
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


def resolve_channel_id(creator: dict, key: str) -> str:
    channel_url = creator.get("YouTube Channel URL", "")
    channel_match = re.search(r"/channel/([A-Za-z0-9_-]+)", channel_url)
    if channel_match:
        return channel_match.group(1)
    handle_match = re.search(r"/@([A-Za-z0-9_.-]+)", channel_url)
    if handle_match:
        handle = handle_match.group(1)
        for candidate in (f"@{handle}", handle):
            payload = youtube_get("channels", {"part": "id", "forHandle": candidate, "key": key}, label=f"handle lookup {candidate}")
            items = payload.get("items", [])
            if items:
                return items[0].get("id", "")
    payload = youtube_get(
        "search",
        {
            "part": "snippet",
            "q": creator.get("Creator / Show Name", ""),
            "type": "channel",
            "maxResults": "1",
            "key": key,
        },
        label=f"channel search {creator.get('Creator / Show Name', '')}",
    )
    items = payload.get("items", [])
    return items[0].get("snippet", {}).get("channelId", "") if items else ""


def youtube_get(endpoint: str, params: dict, label: str = "") -> dict:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{YOUTUBE_API_BASE}/{endpoint}?{query}",
        headers={"User-Agent": "ISYLocalDashboard/0.1"},
    )
    try:
        with open_url(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        remember_youtube_error(f"{label or endpoint}: HTTP {exc.code} {youtube_error_message(exc)}")
        return {}
    except urllib.error.URLError as exc:
        remember_youtube_error(f"{label or endpoint}: network error {exc.reason}")
        return {}
    except TimeoutError:
        remember_youtube_error(f"{label or endpoint}: request timed out")
        return {}


def youtube_error_message(exc: urllib.error.HTTPError) -> str:
    try:
        payload = json.loads(exc.read().decode("utf-8", errors="ignore"))
    except Exception:
        return ""
    errors = payload.get("error", {}).get("errors", [])
    message = payload.get("error", {}).get("message", "")
    reason = errors[0].get("reason", "") if errors else ""
    detail = " ".join(part for part in [reason, message] if part)
    return detail[:160]


def remember_youtube_error(message: str) -> None:
    errors = YOUTUBE_SCAN_STATS.setdefault("errors", [])
    cleaned = re.sub(r"key=[^&\s]+", "key=hidden", message)
    if cleaned not in errors and len(errors) < 8:
        errors.append(cleaned)


def detect_mentions(text: str) -> list[dict]:
    normalized = re.sub(r"\s+", " ", text or "")
    lower = normalized.lower()
    mentions = []
    for phrase in SPONSOR_PHRASES:
        start = 0
        while True:
            index = lower.find(phrase, start)
            if index == -1:
                break
            snippet = text_snippet(normalized, index)
            brand = extract_brand(snippet) or known_brand_in_text(snippet)
            promo_or_url = extract_promo_or_url(snippet)
            if brand or promo_or_url:
                mentions.append(
                    {
                        "brand": brand or brand_from_url(promo_or_url),
                        "snippet": snippet,
                        "promo_or_url": promo_or_url,
                        "source": "phrase",
                    }
                )
            start = index + len(phrase)

    for match in URL_RE.finditer(normalized):
        snippet = text_snippet(normalized, match.start(), before=120, after=180)
        brand = brand_from_url(match.group(1))
        if brand and has_sponsor_context(snippet):
            mentions.append({"brand": brand, "snippet": snippet, "promo_or_url": extract_promo_or_url(snippet), "source": "url"})

    for brand in KNOWN_SPONSOR_BRANDS:
        brand_index = lower.find(brand.lower())
        if brand_index == -1:
            continue
        snippet = text_snippet(normalized, brand_index)
        if has_sponsor_context(snippet):
            mentions.append({"brand": brand, "snippet": snippet, "promo_or_url": extract_promo_or_url(snippet), "source": "known_brand"})

    verified = []
    for mention in mentions:
        verification = verify_sponsor_mention(mention)
        if verification["accepted"]:
            mention.update(verification)
            verified.append(mention)
    return dedupe_mentions(verified)


def text_snippet(text: str, index: int, before: int = 260, after: int = 420) -> str:
    return text[max(0, index - before) : min(len(text), index + after)].strip()


def has_sponsor_context(snippet: str) -> bool:
    lower = (snippet or "").lower()
    return bool(PROMO_RE.search(snippet or "")) or any(phrase in lower for phrase in SPONSOR_PHRASES)


def verify_sponsor_mention(mention: dict) -> dict:
    brand = clean_brand_name(mention.get("brand", ""))
    snippet = mention.get("snippet", "")
    lower = snippet.lower()
    promo_or_url = mention.get("promo_or_url", "")
    score = 0
    reasons = []

    if not brand or brand in IGNORED_BRANDS or len(normalize_key_part(brand)) < 3:
        return {"accepted": False, "brand": brand, "verification_confidence": "Rejected", "verification_notes": "Ignored generic platform or invalid brand."}

    if any(phrase in lower for phrase in EXPLICIT_SPONSOR_PHRASES):
        score += 3
        reasons.append("explicit sponsor language")
    if PROMO_RE.search(snippet):
        score += 2
        reasons.append("promo code")
    if sponsor_url_for_brand(brand, promo_or_url or snippet):
        score += 2
        reasons.append("brand landing page")
        if sponsor_url_has_path(brand, promo_or_url or snippet):
            score += 1
            reasons.append("creator-specific landing path")
    elif URL_RE.search(promo_or_url or snippet):
        score += 1
        reasons.append("nearby URL")
    if any(phrase in lower for phrase in CTA_SPONSOR_PHRASES):
        score += 1
        reasons.append("call to action")
    if brand in KNOWN_SPONSOR_BRANDS:
        score += 1
        reasons.append("known sponsor category")

    if likely_generic_link_context(lower):
        return {"accepted": False, "brand": brand, "verification_confidence": "Rejected", "verification_notes": "Generic creator/platform link, not a sponsor read."}
    if mention.get("source") == "url" and score < 4:
        return {"accepted": False, "brand": brand, "verification_confidence": "Rejected", "verification_notes": "URL-only mention was too weak."}
    if not any(phrase in lower for phrase in EXPLICIT_SPONSOR_PHRASES) and not PROMO_RE.search(snippet) and brand not in KNOWN_SPONSOR_BRANDS and score < 4:
        return {"accepted": False, "brand": brand, "verification_confidence": "Rejected", "verification_notes": "CTA/link mention did not have enough sponsorship evidence."}
    if score < 3:
        return {"accepted": False, "brand": brand, "verification_confidence": "Rejected", "verification_notes": "Insufficient sponsorship evidence."}

    confidence = "High" if score >= 6 else "Medium" if score >= 4 else "Needs Review"
    return {
        "accepted": True,
        "brand": brand,
        "verification_confidence": confidence,
        "verification_notes": ", ".join(reasons) or "Sponsor language detected",
    }


def clean_brand_name(brand: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(brand or "")).strip(" .,-:;|")
    if cleaned.lower().startswith("www "):
        cleaned = cleaned[4:]
    cleaned = re.split(
        r"(?:[.!?]\s*|\s+)(?:thanks|thank|start|sources|facebook|soundcloud|bandcamp|patreon|support|visit|go|use)\b",
        cleaned,
        flags=re.IGNORECASE,
    )[0].strip(" .,-:;|")
    return cleaned


def sponsor_url_for_brand(brand: str, value: str) -> bool:
    brand_key = normalize_key_part(brand)
    for match in URL_RE.finditer(value or ""):
        host = match.group(1).replace("https://", "").replace("http://", "").split("/")[0]
        host = host.removeprefix("www.").lower()
        if host in IGNORE_DOMAINS:
            continue
        domain_brand = normalize_key_part(host.split(".")[0])
        if brand_key and (brand_key in domain_brand or domain_brand in brand_key):
            return True
    return False


def sponsor_url_has_path(brand: str, value: str) -> bool:
    brand_key = normalize_key_part(brand)
    for match in URL_RE.finditer(value or ""):
        raw_url = match.group(1).replace("https://", "").replace("http://", "")
        host, _, path = raw_url.partition("/")
        host = host.removeprefix("www.").lower()
        if host in IGNORE_DOMAINS:
            continue
        domain_brand = normalize_key_part(host.split(".")[0])
        if path and brand_key and (brand_key in domain_brand or domain_brand in brand_key):
            return True
    return False


def likely_generic_link_context(lower_text: str) -> bool:
    generic_patterns = [
        "our website",
        "my website",
        "our channel",
        "follow us",
        "follow me",
        "subscribe",
        "join our patreon",
        "support us on patreon",
        "support me on patreon",
        "linktree",
        "socials",
        "merch",
    ]
    return any(pattern in lower_text for pattern in generic_patterns)


def known_brand_in_text(text: str) -> str:
    lower = (text or "").lower()
    for brand in KNOWN_SPONSOR_BRANDS:
        if brand.lower() in lower:
            return brand
    return ""


def dedupe_mentions(mentions: list[dict]) -> list[dict]:
    seen = set()
    unique = []
    for mention in mentions:
        key = (
            mention.get("brand", "").lower().replace(" ", ""),
            mention.get("promo_or_url", ""),
            mention.get("snippet", "")[:80].lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(mention)
    return unique


def extract_brand(snippet: str) -> str:
    for pattern in BRAND_PATTERNS:
        match = pattern.search(snippet)
        if match:
            brand = match.group(1).strip(" .,-")
            brand = re.split(
                r"(?:[.!?]\s*|\s+)(?:and|get|is|for|to|with|use|go|visit|check|start|http|www)\b",
                brand,
                flags=re.IGNORECASE,
            )[0]
            return brand.strip(" .,-")
    return ""


def extract_promo_or_url(snippet: str) -> str:
    values = []
    promo = PROMO_RE.search(snippet)
    url = URL_RE.search(snippet)
    if promo:
        values.append(f"code:{promo.group(1).upper()}")
    if url:
        values.append(url.group(1).rstrip(".,"))
    return " | ".join(values)


def brand_from_url(value: str) -> str:
    match = URL_RE.search(value or "")
    if not match:
        return ""
    host = match.group(1).replace("https://", "").replace("http://", "").split("/")[0]
    host = host.removeprefix("www.").lower()
    if host in IGNORE_DOMAINS:
        return ""
    return host.split(".")[0].replace("-", " ").title()


def dedupe_findings(rows: list[dict]) -> list[dict]:
    seen = set()
    unique = []
    for row in rows:
        key = finding_key(row)
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


def normalize_key_part(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def finding_key(row: dict) -> tuple[str, str, str]:
    brand = normalize_key_part(row.get("detected_brand"))
    source_url = str(row.get("source_video_url") or "").strip().lower()
    promo = normalize_key_part(row.get("promo_code_or_url"))
    if source_url:
        return (brand, source_url, promo)
    return (
        brand,
        normalize_key_part(row.get("scanned_creator_show")),
        normalize_key_part(row.get("source_video_title")),
    )


def now_timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def load_saved_findings() -> list[dict]:
    if not SAVED_FINDINGS_PATH.exists():
        return []
    try:
        payload = json.loads(SAVED_FINDINGS_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    rows = payload if isinstance(payload, list) else payload.get("findings", [])
    if not isinstance(rows, list):
        return []
    saved_rows = assign_missing_ids([row for row in rows if isinstance(row, dict)])
    for row in saved_rows:
        row.setdefault("result_state", "Archived")
    return saved_rows


def save_findings(rows: list[dict]) -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)
    SAVED_FINDINGS_PATH.write_text(json.dumps(rows, indent=2, sort_keys=True), encoding="utf-8")


def assign_missing_ids(rows: list[dict]) -> list[dict]:
    used_ids = {str(row.get("id")) for row in rows if row.get("id")}
    next_id = 1
    for row in rows:
        if row.get("id"):
            continue
        while str(next_id) in used_ids:
            next_id += 1
        row["id"] = str(next_id)
        used_ids.add(str(next_id))
    return rows


def next_saved_id(rows: list[dict]) -> str:
    numeric_ids = []
    for row in rows:
        try:
            numeric_ids.append(int(row.get("id", 0)))
        except (TypeError, ValueError):
            continue
    return str((max(numeric_ids) if numeric_ids else 0) + 1)


def increment_scan_count(value: object) -> int:
    try:
        return int(value or 1) + 1
    except (TypeError, ValueError):
        return 2


def merge_saved_findings(new_rows: list[dict]) -> tuple[list[dict], int, int]:
    timestamp = now_timestamp()
    existing_rows = load_saved_findings()
    for existing_row in existing_rows:
        existing_row["result_state"] = "Archived"
    merged_by_key = {finding_key(row): row for row in existing_rows}
    new_count = 0
    duplicate_count = 0

    for row in dedupe_findings(new_rows):
        key = finding_key(row)
        if key in merged_by_key:
            existing = merged_by_key[key]
            preserved = {
                "id": existing.get("id"),
                "status": existing.get("status", "New"),
                "review_notes": existing.get("review_notes", ""),
                "first_seen_at": existing.get("first_seen_at", timestamp),
                "scan_count": increment_scan_count(existing.get("scan_count")),
                "result_state": "Archived",
            }
            existing.update(row)
            existing.update(preserved)
            existing["last_seen_at"] = timestamp
            duplicate_count += 1
        else:
            row["id"] = next_saved_id(existing_rows)
            row["status"] = row.get("status") or "New"
            row["first_seen_at"] = timestamp
            row["last_seen_at"] = timestamp
            row["scan_count"] = 1
            row["result_state"] = "New Result"
            existing_rows.append(row)
            merged_by_key[key] = row
            new_count += 1

    existing_rows.sort(key=lambda item: (item.get("brand_priority_score", 0), item.get("last_seen_at", "")), reverse=True)
    save_findings(existing_rows)
    return existing_rows, new_count, duplicate_count


def ensure_findings() -> list[dict]:
    global FINDINGS
    if not FINDINGS:
        FINDINGS = load_saved_findings()
    return FINDINGS


def csv_text(rows: list[dict]) -> str:
    output = StringIO()
    fieldnames = [
        "scanned_creator_show",
        "source_video_title",
        "source_video_url",
        "published_date",
        "detected_brand",
        "sponsor_context_snippet",
        "promo_code_or_url",
        "verification_confidence",
        "verification_notes",
        "sponsor_category",
        "creator_similarity_score",
        "audience_similarity_score",
        "sponsor_relevance_score",
        "brand_priority_score",
        "recommended_package_fit",
        "why_pursue_this_brand",
        "suggested_next_action",
        "status",
        "result_state",
        "first_seen_at",
        "last_seen_at",
        "scan_count",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in fieldnames})
    return output.getvalue()


def dashboard() -> bytes:
    scanner_status = "YouTube API" if youtube_api_key() else "CSV demo"
    return page(
        "DeFranco Media GTM Dashboard",
        f"""<main class="shell">
  <section class="topbar"><div><p class="eyebrow">DeFranco Media</p><h1>GTM Dashboard</h1></div><span class="status">UI refreshed</span></section>
  <section class="hero-panel">
    <div>
      <p class="eyebrow">Sponsor intelligence workspace</p>
      <h2>Find sponsor signals, review leads, and keep GTM coverage moving.</h2>
      <p>Start with the Sponsor Scanner for transcript-aware YouTube monitoring, then review brands in Sponsor Tracking before any outreach.</p>
    </div>
    <div class="hero-metrics">
      <div><span>Target Shows</span><strong>{len(read_creators())}</strong></div>
      <div><span>Scanner Mode</span><strong>{scanner_status}</strong></div>
      <div><span>Human Review</span><strong>Required</strong></div>
    </div>
  </section>
  <section class="panel">
    <h2>Lead Generation Sections</h2>
    <div class="dashboard-grid">
      <a class="dashboard-card" href="/lead-queue"><h3>Lead Queue</h3><p>Process incoming leads, enrich data, and prepare HubSpot payloads.</p><span class="status">Local</span></a>
      <a class="dashboard-card" href="/sponsor-scanner"><h3>Sponsor Scanner</h3><p>Scan creator content for sponsor signals and brand opportunities.</p><span class="status">{scanner_status}</span></a>
      <a class="dashboard-card" href="/sponsor-tracking"><h3>Sponsor Tracking</h3><p>Track, filter, and manage sponsor findings. Generate next actions.</p><span class="status">Local</span></a>
      <a class="dashboard-card" href="/target-shows"><h3>Target Shows</h3><p>View and update the creator/show watchlist that powers the scanner.</p><span class="status">{len(read_creators())} shows</span></a>
      <a class="dashboard-card" href="/contacts"><h3>Contacts Directory</h3><p>Brand contact emails and information for outreach.</p><span class="status">Local</span></a>
    </div>
  </section>
</main>""",
    )


def lead_queue() -> bytes:
    return page(
        "Lead Queue | ISY",
        """<main class="shell">
  <section class="topbar"><div><p class="eyebrow"><a href="/">Dashboard</a> / Lead Queue</p><h1>ISY Lead Queue</h1></div><span class="status">Local</span></section>
  <section class="panel">
    <div class="actions top-actions"><a class="button secondary" href="/sponsor-scanner">Sponsor Scanner</a><a class="button secondary" href="/sponsor-tracking">Sponsor Tracking</a></div>
    <form method="post" action="/leads/intake">
      <label for="raw_text">Quick Slack-style intake</label>
      <textarea id="raw_text" name="raw_text" rows="5" placeholder="Hey ISY — check out Pivot Agency, pivotmediaagency.com. Shark brought this to me, they do influencer buying for DTC brands."></textarea>
      <button type="submit">Create review prompt</button>
    </form>
  </section>
</main>""",
    )


def sponsor_scanner() -> bytes:
    mode = "YouTube API enabled" if youtube_api_key() else "CSV demo mode"
    helper = (
        "This scan will query recent YouTube videos, attempt transcripts/captions, scan descriptions, then add curated CSV sponsor seeds as fallback."
        if youtube_api_key()
        else "No YOUTUBE_API_KEY found in .env, so scans use the static Known / Recent Sponsors column."
    )
    return page(
        "Sponsor Signal Scanner",
        f"""<main class="shell">
  <section class="topbar"><div><p class="eyebrow"><a href="/">Dashboard</a> / Sponsor Scanner</p><h1>Sponsor Signal Scanner</h1></div><span class="status">{mode}</span></section>
  <section class="hero-panel compact">
    <div>
      <p class="eyebrow">YouTube-first sponsor discovery</p>
      <h2>Scan recent videos, captions, transcripts, descriptions, promo codes, and sponsor landing pages.</h2>
      <p>No outreach is sent. Findings are staged for human review and manual next steps.</p>
    </div>
  </section>
  <section class="panel">
    <form method="post" action="/sponsor-scanner/run"><button type="submit">Scan sponsor signals</button></form>
    <p class="helper">{esc(helper)}</p>
    <h2>V1 Guardrails</h2><ul><li>YouTube only.</li><li>No LinkedIn scraping.</li><li>No automatic HubSpot push or outreach.</li><li>Human review required before any brand action.</li></ul>
  </section>
</main>""",
    )


def sponsor_tracking(query: dict[str, list[str]]) -> bytes:
    view = query.get("view", ["new"])[0]
    status = query.get("status", [""])[0]
    brand = query.get("brand", [""])[0].lower()
    creator = query.get("creator", [""])[0].lower()
    all_rows = ensure_findings()
    new_count = sum(1 for row in all_rows if row.get("result_state") == "New Result")
    archived_count = len(all_rows) - new_count
    active_view = "archived" if view == "archived" else "new"
    rows = [
        row
        for row in all_rows
        if (row.get("result_state") == "New Result") == (active_view == "new")
    ]
    if status:
        rows = [row for row in rows if row["status"] == status]
    if brand:
        rows = [row for row in rows if brand in row["detected_brand"].lower()]
    if creator:
        rows = [row for row in rows if creator in row["scanned_creator_show"].lower()]
    body_rows = "\n".join(
        f"""<tr><td><strong>{esc(row['detected_brand'])}</strong><br><span class="muted">{esc(row['sponsor_category'])}</span></td><td>{esc(row['scanned_creator_show'])}<br><span class="muted">{esc(row.get('scan_source', ''))}</span></td><td>{row['brand_priority_score']}</td><td><strong>{esc(row.get('verification_confidence', 'Needs Review'))}</strong><br><span class="muted">{esc(row.get('verification_notes', ''))}</span></td><td><span class="status-badge status-new">{esc(row['status'])}</span><br><span class="muted">Seen {esc(row.get('scan_count', 1))}x</span></td><td>{esc(row.get('last_seen_at', ''))}</td><td><a href="/sponsor-tracking/{row['id']}">View</a></td></tr>"""
        for row in rows
    )
    download_button = (
        f"""<a class="button secondary" href="/outputs/{esc(LAST_OUTPUT_NAME)}">Download Latest CSV</a>"""
        if LAST_OUTPUT_NAME
        else ""
    )
    return page(
        "Sponsor Tracking | ISY",
        f"""<main class="shell wide">
  <section class="topbar"><div><p class="eyebrow"><a href="/">Dashboard</a> / Sponsor Tracking</p><h1>Sponsor Findings</h1></div><span class="status">{len(all_rows)} saved findings</span></section>
  <section class="panel">
    <div class="actions top-actions"><a class="button secondary" href="/sponsor-scanner">Run New Scan</a>{download_button}<a class="button secondary" href="/data/target_shows.csv">Download Target Shows CSV</a></div>
    <p class="helper">Last scan mode: {esc(LAST_SCAN_MODE)}</p>
    <div class="tabs">
      <a class="tab {'active' if active_view == 'new' else ''}" href="/sponsor-tracking?view=new">New Results <span>{new_count}</span></a>
      <a class="tab {'active' if active_view == 'archived' else ''}" href="/sponsor-tracking?view=archived">Archived Previous Results <span>{archived_count}</span></a>
    </div>
    <form method="get" class="filter-form"><input type="hidden" name="view" value="{esc(active_view)}"><input name="brand" placeholder="Filter by brand..." value="{esc(brand)}"><input name="creator" placeholder="Filter by creator..." value="{esc(creator)}"><button type="submit">Filter</button></form>
    <div class="table-wrap"><table><thead><tr><th>Brand</th><th>Creator / Source</th><th>Score</th><th>Verification</th><th>Status</th><th>Last Seen</th><th>Actions</th></tr></thead><tbody>{body_rows if body_rows else f'<tr><td colspan="7" class="muted">No {esc(active_view)} findings yet. Run a scan to get started.</td></tr>'}</tbody></table></div>
  </section>
</main>""",
    )


def sponsor_finding_detail(finding_id: str) -> bytes:
    finding = next((row for row in ensure_findings() if row["id"] == finding_id), None)
    if not finding:
        return page(
            "Finding Not Found | ISY",
            f"""<main class="shell">
  <section class="topbar"><div><p class="eyebrow"><a href="/sponsor-tracking">Sponsor Tracking</a></p><h1>Finding Not Found</h1></div></section>
  <section class="panel"><p>No sponsor finding exists for ID {esc(finding_id)}.</p></section>
</main>""",
        )

    return page(
        f"{finding['detected_brand']} | Sponsor Tracking",
        f"""<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow"><a href="/">Dashboard</a> / <a href="/sponsor-tracking">Sponsor Tracking</a></p><h1>{esc(finding['detected_brand'])}</h1></div>
    <span class="status">{esc(finding['status'])}</span>
  </section>
  <section class="panel">
    <div class="summary">
      <div><span>Creator / Show</span><strong>{esc(finding['scanned_creator_show'])}</strong></div>
      <div><span>Priority Score</span><strong>{finding['brand_priority_score']}</strong></div>
      <div><span>Category</span><strong>{esc(finding['sponsor_category'])}</strong></div>
      <div><span>Package Fit</span><strong>{esc(finding['recommended_package_fit'])}</strong></div>
      <div><span>Verification</span><strong>{esc(finding.get('verification_confidence', 'Needs Review'))}</strong></div>
      <div><span>Scan Source</span><strong>{esc(finding.get('scan_source', ''))}</strong></div>
      <div><span>Section</span><strong>{esc(finding.get('result_state', 'Archived'))}</strong></div>
      <div><span>Seen</span><strong>{esc(finding.get('scan_count', 1))}x</strong></div>
      <div><span>First Seen</span><strong>{esc(finding.get('first_seen_at', ''))}</strong></div>
      <div><span>Last Seen</span><strong>{esc(finding.get('last_seen_at', ''))}</strong></div>
    </div>

    <h2>Why Pursue</h2>
    <p>{esc(finding['why_pursue_this_brand'])}</p>

    <h2>Sponsor Context</h2>
    <pre class="prompt">{esc(finding['sponsor_context_snippet'])}</pre>

    <h2>Verification Notes</h2>
    <p>{esc(finding.get('verification_notes', 'Needs human review.'))}</p>

    <h2>Suggested Next Action</h2>
    <p>{esc(finding['suggested_next_action'])}</p>

    <h2>Source</h2>
    <p><a href="{esc(finding['source_video_url'])}">{esc(finding['source_video_title'])}</a></p>

    <div class="actions">
      <a class="button secondary" href="/sponsor-tracking">Back to Sponsor Tracking</a>
      <a class="button secondary" href="/contacts">Contacts Directory</a>
      <a class="button secondary" href="/lead-queue">Create Lead Manually</a>
    </div>
  </section>
</main>""",
    )


def contacts() -> bytes:
    rows = "".join(f"<tr><td>{esc(c['brand'])}</td><td>{esc(c['name'])}</td><td>{esc(c['email'])}</td></tr>" for c in CONTACTS)
    return page(
        "Contacts Directory | ISY",
        f"""<main class="shell wide">
  <section class="topbar"><div><p class="eyebrow"><a href="/">Dashboard</a> / Contacts</p><h1>Contacts Directory</h1></div><span class="status">{len(CONTACTS)} contacts</span></section>
  <section class="panel"><div class="table-wrap"><table><thead><tr><th>Brand</th><th>Name</th><th>Email</th></tr></thead><tbody>{rows if rows else '<tr><td colspan="3" class="muted">No contacts yet.</td></tr>'}</tbody></table></div></section>
</main>""",
    )


def target_shows() -> bytes:
    rows = "".join(
        f"""<tr>
  <td><strong>{esc(row.get('Creator / Show Name', ''))}</strong><br><span class="muted">{esc(row.get('Content Category', ''))}</span></td>
  <td><a href="{esc(row.get('YouTube Channel URL', ''))}">Channel</a></td>
  <td>{esc(row.get('Audience Overlap Guess', ''))}</td>
  <td>{esc(row.get('Sponsor Relevance Score 1-5', ''))}</td>
  <td>{esc(row.get('Priority', ''))}</td>
  <td>{esc(row.get('Intro Owner', ''))}</td>
</tr>"""
        for row in read_creators()
    )
    return page(
        "Target Shows | ISY",
        f"""<main class="shell wide">
  <section class="topbar"><div><p class="eyebrow"><a href="/">Dashboard</a> / Target Shows</p><h1>Target Shows</h1></div><span class="status">{len(read_creators())} shows</span></section>
  <section class="panel">
    <p class="helper">The scanner reads <code>data/target_shows.csv</code> on every scan. Import this CSV into Google Sheets, edit the show list there, then export/replace the CSV before the next scan.</p>
    <div class="actions top-actions"><a class="button secondary" href="/data/target_shows.csv">Download Target Shows CSV</a><a class="button secondary" href="/sponsor-scanner">Run Scanner</a></div>
    <div class="table-wrap"><table><thead><tr><th>Show</th><th>YouTube</th><th>Audience Guess</th><th>Sponsor Score</th><th>Priority</th><th>Intro Owner</th></tr></thead><tbody>{rows}</tbody></table></div>
  </section>
</main>""",
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/":
            return self.send_bytes(dashboard(), "text/html; charset=utf-8")
        if path == "/lead-queue":
            return self.send_bytes(lead_queue(), "text/html; charset=utf-8")
        if path == "/sponsor-scanner":
            return self.send_bytes(sponsor_scanner(), "text/html; charset=utf-8")
        if path == "/sponsor-tracking":
            return self.send_bytes(sponsor_tracking(query), "text/html; charset=utf-8")
        if path.startswith("/sponsor-tracking/"):
            finding_id = path.rsplit("/", 1)[-1]
            return self.send_bytes(sponsor_finding_detail(finding_id), "text/html; charset=utf-8")
        if path == "/contacts":
            return self.send_bytes(contacts(), "text/html; charset=utf-8")
        if path == "/target-shows":
            return self.send_bytes(target_shows(), "text/html; charset=utf-8")
        if path.startswith("/static/"):
            target = ROOT / "app" / unquote(path.lstrip("/"))
            if target.exists():
                return self.send_bytes(target.read_bytes(), "text/css")
        if path.startswith("/data/"):
            target = ROOT / unquote(path.lstrip("/"))
            if target.exists():
                return self.send_bytes(target.read_bytes(), "text/csv")
        if path.startswith("/outputs/"):
            target = ROOT / unquote(path.lstrip("/"))
            if target.exists():
                return self.send_bytes(target.read_bytes(), "text/csv")
        self.send_error(404)

    def do_POST(self) -> None:
        global FINDINGS, LAST_OUTPUT_NAME
        if self.path == "/sponsor-scanner/run":
            scanned_rows = scan_sponsors()
            FINDINGS, new_count, duplicate_count = merge_saved_findings(scanned_rows)
            global LAST_SCAN_MODE
            LAST_SCAN_MODE = f"{LAST_SCAN_MODE}. Saved queue: {new_count} new, {duplicate_count} already seen, {len(FINDINGS)} total."
            OUTPUT_DIR.mkdir(exist_ok=True)
            name = f"sponsor_signal_findings_{int(time.time())}.csv"
            (OUTPUT_DIR / name).write_text(csv_text(FINDINGS), encoding="utf-8")
            LAST_OUTPUT_NAME = name
            return self.send_bytes(sponsor_tracking({}), "text/html; charset=utf-8")
        if self.path == "/leads/intake":
            return self.send_bytes(lead_queue(), "text/html; charset=utf-8")
        self.send_error(404)

    def send_bytes(self, payload: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.end_headers()
        self.wfile.write(payload)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8002
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Serving ISY dashboard at http://127.0.0.1:{port}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
