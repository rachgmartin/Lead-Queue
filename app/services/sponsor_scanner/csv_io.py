from __future__ import annotations

import csv
import io
from pathlib import Path

from .models import Creator, SponsorFinding


def _parse_int(value: str, default: int = 3) -> int:
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def _parse_sponsors(value: str) -> list[str]:
    if not value:
        return []
    return [s.strip() for s in value.split(";") if s.strip()]


def parse_creators_csv(content: str) -> list[Creator]:
    """Parse CSV content string into a list of Creator objects."""
    creators: list[Creator] = []
    reader = csv.DictReader(io.StringIO(content))
    for row in reader:
        creators.append(
            Creator(
                name=row.get("Creator / Show Name", row.get("name", row.get("Name", ""))),
                channel_id=row.get("channel_id", row.get("Channel ID")) or None,
                channel_url=row.get("YouTube Channel URL", row.get("channel_url", row.get("Channel URL"))) or None,
                content_category=row.get("Content Category", ""),
                why_relevant=row.get("Why Similar or Relevant to Phil", ""),
                audience_overlap=row.get("Audience Overlap Guess", ""),
                format_similarity_score=_parse_int(row.get("Format Similarity Score 1-5", "3")),
                audience_similarity_score=_parse_int(row.get("Audience Similarity Score 1-5", "3")),
                sponsor_relevance_score=_parse_int(row.get("Sponsor Relevance Score 1-5", "3")),
                known_sponsors=_parse_sponsors(row.get("Known / Recent Sponsors", "")),
                notes=row.get("Notes", ""),
                priority=row.get("Priority", "Medium"),
            )
        )
    return creators


def read_creators_csv(path: str) -> list[Creator]:
    """Read creators from a CSV file path."""
    file_path = Path(path)
    if not file_path.exists():
        return []
    return parse_creators_csv(file_path.read_text(encoding="utf-8-sig"))


def findings_to_csv(findings: list[SponsorFinding]) -> str:
    """Convert findings to CSV string."""
    output = io.StringIO()
    fieldnames = [
        "scanned_creator_show",
        "source_video_title",
        "source_video_url",
        "published_date",
        "detected_brand",
        "sponsor_context_snippet",
        "promo_code_or_url",
        "sponsor_category",
        "brand_priority_score",
        "recommended_package_fit",
        "why_pursue_this_brand",
        "suggested_next_action",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for finding in findings:
        writer.writerow(
            {
                "scanned_creator_show": finding.scanned_creator_show,
                "source_video_title": finding.source_video_title,
                "source_video_url": finding.source_video_url,
                "published_date": finding.published_date,
                "detected_brand": finding.detected_brand,
                "sponsor_context_snippet": finding.sponsor_context_snippet,
                "promo_code_or_url": finding.promo_code_or_url,
                "sponsor_category": finding.sponsor_category,
                "brand_priority_score": finding.brand_priority_score,
                "recommended_package_fit": finding.recommended_package_fit,
                "why_pursue_this_brand": finding.why_pursue_this_brand,
                "suggested_next_action": finding.suggested_next_action,
            }
        )
    return output.getvalue()
