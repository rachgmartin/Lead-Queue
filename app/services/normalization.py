from __future__ import annotations

import re
from urllib.parse import urlparse


LEGAL_SUFFIXES = {
    "inc",
    "llc",
    "ltd",
    "co",
    "corp",
    "corporation",
    "company",
    "agency",
    "media",
    "group",
}


def normalize_url(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().strip(".,)")
    if not cleaned:
        return None
    if "://" not in cleaned:
        cleaned = f"https://{cleaned}"
    return cleaned


def extract_domain(value: str | None) -> str | None:
    url = normalize_url(value)
    if not url:
        return None
    parsed = urlparse(url)
    host = parsed.netloc or parsed.path.split("/")[0]
    host = host.lower().strip()
    if host.startswith("www."):
        host = host[4:]
    return host or None


def normalize_company_name(value: str | None) -> str:
    if not value:
        return ""
    normalized = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    tokens = [token for token in normalized.split() if token not in LEGAL_SUFFIXES]
    return " ".join(tokens)


def title_from_domain(domain: str | None) -> str | None:
    if not domain:
        return None
    stem = domain.split(".")[0]
    words = re.sub(r"[-_]+", " ", stem).strip()
    return words.title() if words else None
