from __future__ import annotations

from app.models import LeadType


def recommend_package_fit(lead_type: LeadType, notes: str | None, enrichment_data: dict) -> dict:
    text = " ".join(
        filter(None, [notes, enrichment_data.get("description"), " ".join(enrichment_data.get("signals", []))])
    ).lower()
    verticals = set(enrichment_data.get("verticals", []))
    recommendations: list[dict] = []

    if lead_type == LeadType.agency or any(keyword in text for keyword in ["influencer", "creator", "media buying"]):
        recommendations.append(
            {
                "package": "Full DeFranco Media package",
                "reason": "Agency or creator-buying signals suggest a multi-property proposal may fit best.",
            }
        )

    if verticals & {"consumer", "dtc", "tech", "finance", "news"} or any(
        keyword in text for keyword in ["news", "current events", "consumer", "tech", "finance", "dtc"]
    ):
        recommendations.append({"package": "PDS main show", "reason": "Broad audience and news-adjacent reach."})

    if any(keyword in text for keyword in ["entertainment", "creator", "culture", "lifestyle", "comedy"]):
        recommendations.append({"package": "Crashing Out", "reason": "Culture and creator-relevant positioning."})

    if any(keyword in text for keyword in ["faith", "values", "wellness", "family", "community"]):
        recommendations.append({"package": "In Good Faith", "reason": "Values-led or wellness/community fit."})

    if any(keyword in text for keyword in ["short form", "clips", "social", "performance", "creator"]):
        recommendations.append({"package": "PDS Clips", "reason": "Short-form/social performance angle."})

    if any(keyword in text for keyword in ["newsletter", "email", "daily", "finance", "consumer", "dtc"]):
        recommendations.append({"package": "Daily Dip newsletter", "reason": "Email-friendly consumer or news context."})

    if not recommendations:
        recommendations.append({"package": "PDS main show", "reason": "Default review starting point for broad awareness."})

    seen = set()
    unique = []
    for item in recommendations:
        if item["package"] not in seen:
            seen.add(item["package"])
            unique.append(item)

    return {"recommendations": unique[:4]}
