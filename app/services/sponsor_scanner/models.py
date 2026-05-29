from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Creator:
    name: str
    channel_id: str | None = None
    channel_url: str | None = None
    content_category: str = ""
    why_relevant: str = ""
    audience_overlap: str = ""
    format_similarity_score: int = 3
    audience_similarity_score: int = 3
    sponsor_relevance_score: int = 3
    known_sponsors: list[str] = field(default_factory=list)
    notes: str = ""
    priority: str = "Medium"


@dataclass
class SponsorFinding:
    detected_brand: str
    sponsor_category: str
    scanned_creator_show: str
    brand_priority_score: int
    recommended_package_fit: str
    why_pursue_this_brand: str
    suggested_next_action: str
    source_video_title: str = ""
    source_video_url: str = ""
    published_date: str = ""
    sponsor_context_snippet: str = ""
    promo_code_or_url: str = ""
