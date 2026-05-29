from __future__ import annotations

import re


SPONSOR_LANGUAGE = [
    "sponsored by",
    "this episode is sponsored",
    "this video is sponsored",
    "this show is sponsored",
    "sponsor of today",
    "today's sponsor",
    "support for this",
    "thanks to",
    "thanks again to",
    "brought to you by",
    "partnered with",
    "our partner",
    "use code",
    "promo code",
    "coupon code",
    "go to",
    "visit",
    "check out",
    "get started",
    "link below",
    "link in description",
    "link in the description",
]

CATEGORY_KEYWORDS = {
    "Consumer / DTC": ["coffee", "drink", "food", "apparel", "mattress", "meal", "delivery", "skincare"],
    "Tech / SaaS": ["vpn", "software", "app", "ai", "cloud", "hosting", "password", "security"],
    "Finance": ["bank", "invest", "crypto", "card", "credit", "budget", "trading"],
    "Health / Wellness": ["health", "wellness", "therapy", "fitness", "sleep", "vitamin"],
    "Creator / Media": ["creator", "podcast", "newsletter", "video", "editing", "streaming"],
    "Education": ["learn", "course", "classes", "skill", "language"],
}

BRAND_AFTER_PATTERNS = [
    re.compile(r"(?:sponsored by|brought to you by|thanks to|thanks again to|partnered with|our partner)\s+([A-Z][A-Za-z0-9&'. -]{2,50})"),
    re.compile(r"(?:this episode is sponsored by|this video is sponsored by|this show is sponsored by)\s+([A-Z][A-Za-z0-9&'. -]{2,50})"),
    re.compile(r"(?:support for this(?: episode| video| show)? comes from)\s+([A-Z][A-Za-z0-9&'. -]{2,50})"),
    re.compile(r"(?:today's sponsor|sponsor of today)\s+(?:is|:)?\s*([A-Z][A-Za-z0-9&'. -]{2,50})"),
]
URL_RE = re.compile(r"(https?://[^\s)]+|[a-zA-Z0-9-]+\.(?:com|co|io|ai|tv|gg|net|org|fm|me)/?[^\s)]*)")
PROMO_RE = re.compile(r"(?:code|promo code|coupon code|use code)\s+([A-Z0-9][A-Z0-9_-]{2,20})", re.IGNORECASE)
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
    "discord.gg",
    "facebook.com",
    "instagram.com",
    "itunes.apple.com",
    "linkedin.com",
    "patreon.com",
    "reddit.com",
    "spotify.com",
    "tiktok.com",
    "twitter.com",
    "x.com",
    "youtu.be",
    "youtube.com",
}


def detect_sponsor_mentions(text: str) -> list[dict]:
    if not text:
        return []

    normalized = re.sub(r"\s+", " ", text)
    findings: list[dict] = []
    lower = normalized.lower()
    for phrase in SPONSOR_LANGUAGE:
        start = 0
        while True:
            index = lower.find(phrase, start)
            if index == -1:
                break
            snippet = _snippet(normalized, index)
            brand = _extract_brand(snippet) or _known_brand_in_text(snippet)
            promo_or_url = _extract_promo_or_url(snippet)
            if brand or promo_or_url:
                findings.append(
                    {
                        "brand": brand or _brand_from_url(promo_or_url),
                        "snippet": snippet,
                        "promo_or_url": promo_or_url,
                    }
                )
            start = index + len(phrase)

    for match in URL_RE.finditer(normalized):
        snippet = _snippet(normalized, match.start(), radius=340)
        brand = _brand_from_url(match.group(1))
        if brand and _has_sponsor_context(snippet):
            findings.append({"brand": brand, "snippet": snippet, "promo_or_url": _extract_promo_or_url(snippet)})

    for brand in KNOWN_SPONSOR_BRANDS:
        index = lower.find(brand.lower())
        if index == -1:
            continue
        snippet = _snippet(normalized, index, radius=340)
        if _has_sponsor_context(snippet):
            findings.append({"brand": brand, "snippet": snippet, "promo_or_url": _extract_promo_or_url(snippet)})
    return _dedupe_mentions(findings)


def known_sponsor_mentions(known_sponsors: str, context: str) -> list[dict]:
    mentions: list[dict] = []
    for brand in re.split(r"[,;/|]", known_sponsors or ""):
        cleaned = brand.strip()
        if not cleaned:
            continue
        mentions.append(
            {
                "brand": cleaned,
                "snippet": f"Known/recent sponsor from curated input. {context}".strip(),
                "promo_or_url": _extract_promo_or_url(context),
            }
        )
    return _dedupe_mentions(mentions)


def categorize_sponsor(brand: str, snippet: str) -> str:
    haystack = f"{brand} {snippet}".lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in haystack for keyword in keywords):
            return category
    return "Other / Needs Review"


def normalize_brand(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "", (value or "").lower())
    return cleaned


def _extract_brand(snippet: str) -> str:
    for pattern in BRAND_AFTER_PATTERNS:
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


def _extract_promo_or_url(snippet: str) -> str:
    url = URL_RE.search(snippet)
    promo = PROMO_RE.search(snippet)
    values = []
    if promo:
        values.append(f"code:{promo.group(1).upper()}")
    if url:
        values.append(url.group(1).rstrip(".,"))
    return " | ".join(values)


def _brand_from_url(value: str) -> str:
    match = URL_RE.search(value or "")
    if not match:
        return ""
    host = match.group(1).replace("https://", "").replace("http://", "").split("/")[0]
    host = host.removeprefix("www.").lower()
    if host in IGNORE_DOMAINS:
        return ""
    return host.split(".")[0].replace("-", " ").title()


def _snippet(text: str, index: int, radius: int = 220) -> str:
    start = max(0, index - radius)
    end = min(len(text), index + radius)
    return text[start:end].strip()


def _has_sponsor_context(snippet: str) -> bool:
    lower = (snippet or "").lower()
    return bool(PROMO_RE.search(snippet or "")) or any(phrase in lower for phrase in SPONSOR_LANGUAGE)


def _known_brand_in_text(text: str) -> str:
    lower = (text or "").lower()
    for brand in KNOWN_SPONSOR_BRANDS:
        if brand.lower() in lower:
            return brand
    return ""


def _dedupe_mentions(mentions: list[dict]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    unique = []
    for mention in mentions:
        brand = (mention.get("brand") or "").strip()
        key = (normalize_brand(brand), mention.get("promo_or_url") or "")
        if not brand or key in seen:
            continue
        seen.add(key)
        unique.append(mention)
    return unique
