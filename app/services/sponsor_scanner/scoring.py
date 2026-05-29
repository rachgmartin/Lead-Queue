from __future__ import annotations

from app.services.sponsor_scanner.models import CreatorInput


TARGET_CATEGORIES = {
    "Tech / SaaS": 2,
    "Consumer / DTC": 2,
    "Finance": 2,
    "Health / Wellness": 1,
    "Creator / Media": 2,
    "Education": 1,
}


def score_brand_priority(creator: CreatorInput, sponsor_category: str, duplicate_count: int) -> int:
    score = (
        creator.format_similarity_score
        + creator.audience_similarity_score
        + creator.sponsor_relevance_score
        + TARGET_CATEGORIES.get(sponsor_category, 0)
    )
    if creator.priority.lower() == "high":
        score += 2
    elif creator.priority.lower() == "medium":
        score += 1
    if duplicate_count > 1:
        score += min(3, duplicate_count - 1)
    return max(1, min(20, score))


def recommend_package_fit(creator: CreatorInput, sponsor_category: str, snippet: str) -> str:
    text = f"{creator.content_category} {creator.audience_overlap_guess} {sponsor_category} {snippet}".lower()
    if creator.format_similarity_score >= 4 and creator.audience_similarity_score >= 4:
        return "Full DeFranco Media package"
    if any(keyword in text for keyword in ["news", "politics", "current events", "finance", "tech"]):
        return "Philip DeFranco Show"
    if any(keyword in text for keyword in ["culture", "comedy", "creator", "commentary", "internet"]):
        return "Crashing Out"
    if any(keyword in text for keyword in ["faith", "wellness", "values", "family", "community"]):
        return "In Good Faith"
    if any(keyword in text for keyword in ["short", "clips", "social", "performance"]):
        return "PDS Clips"
    if any(keyword in text for keyword in ["newsletter", "email", "daily", "consumer", "dtc"]):
        return "Daily Dip newsletter"
    return "Philip DeFranco Show"


def why_pursue(creator: CreatorInput, brand: str, category: str, duplicate_count: int) -> str:
    repeat_signal = ""
    if duplicate_count > 1:
        repeat_signal = f" It appeared across {duplicate_count} scanned sponsor mentions, which suggests repeat activity."
    return (
        f"{brand} is already sponsoring {creator.creator_show_name}, a {creator.content_category} creator/show with "
        f"{creator.audience_overlap_guess.lower() or 'possible'} audience overlap. The category is {category}, "
        f"and the curated relevance score is {creator.sponsor_relevance_score}/5.{repeat_signal}"
    )


def suggested_next_action(priority_score: int) -> str:
    if priority_score >= 15:
        return "Human review: qualify brand, check existing CRM ownership, then consider sponsor package pitch."
    if priority_score >= 10:
        return "Human review: add to watchlist and validate spend/category fit before outreach."
    return "Human review: keep as low-priority signal unless more sponsor activity appears."
