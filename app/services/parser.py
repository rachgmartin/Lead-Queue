from __future__ import annotations

import re

from app.models import LeadIntake
from app.services.normalization import extract_domain, normalize_url, title_from_domain


URL_RE = re.compile(r"(https?://[^\s,]+|(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}[^\s,]*)")
LINKEDIN_RE = re.compile(r"(https?://)?([a-zA-Z]+\.)?linkedin\.com/[^\s,]+", re.IGNORECASE)
SOURCE_PATTERNS = [
    re.compile(r"\b(?:from|via|referred by|brought (?:this )?to me by)\s+([A-Z][A-Za-z0-9_-]+)", re.IGNORECASE),
    re.compile(r"\b([A-Z][A-Za-z0-9_-]+)\s+brought this to me\b", re.IGNORECASE),
]


def parse_intake(intake: LeadIntake) -> LeadIntake:
    raw = intake.raw_text or intake.notes or ""
    website = intake.website
    linkedin_url = intake.linkedin_url

    linkedin_match = LINKEDIN_RE.search(raw)
    if linkedin_match and not linkedin_url:
        linkedin_url = normalize_url(linkedin_match.group(0))

    urls = [match.group(0) for match in URL_RE.finditer(raw)]
    for url in urls:
        if "linkedin.com" in url.lower():
            continue
        if not website:
            website = normalize_url(url)
            break

    source_contact = intake.source_contact
    for pattern in SOURCE_PATTERNS:
        match = pattern.search(raw)
        if match and not source_contact:
            source_contact = match.group(1).strip()
            break

    name = intake.name
    if not name:
        name = _extract_company_name(raw, website)

    notes = intake.notes
    if intake.raw_text and not intake.notes:
        notes = _clean_note(raw, urls)

    return LeadIntake(
        name=name,
        website=normalize_url(website),
        linkedin_url=normalize_url(linkedin_url),
        source=intake.source,
        source_contact=source_contact,
        notes=notes,
        created_by=intake.created_by,
        raw_text=intake.raw_text,
    )


def _extract_company_name(raw: str, website: str | None) -> str | None:
    quoted = re.search(r"check out\s+([^,.;]+)", raw, re.IGNORECASE)
    if quoted:
        return quoted.group(1).strip(" -")

    before_url = re.search(r"(?:lead|brand|agency|firm)?\s*[:\-]?\s*([A-Z][A-Za-z0-9& .'-]{2,})\s+(?:https?://|[a-zA-Z0-9-]+\.)", raw)
    if before_url:
        return before_url.group(1).strip(" -")

    return title_from_domain(extract_domain(website))


def _clean_note(raw: str, urls: list[str]) -> str:
    cleaned = raw
    for url in urls:
        cleaned = cleaned.replace(url, "")
    cleaned = re.sub(r"^hey\s+isy\s*[—-]?\s*", "", cleaned, flags=re.IGNORECASE).strip()
    return re.sub(r"\s+", " ", cleaned)
