from __future__ import annotations

from app.models import DuplicateCandidate, LeadType, Priority

WARM_SOURCE_NAMES = {"shark", "davin", "shelby", "rachel", "karlie", "dimas", "ariel"}
TARGET_VERTICALS = {"dtc", "consumer", "entertainment", "tech", "finance", "wellness", "lifestyle", "news", "creator"}


def score_priority(
    lead_type: LeadType,
    notes: str | None,
    enrichment_data: dict,
    source_contact: str | None,
    duplicates: list[DuplicateCandidate],
) -> tuple[Priority, list[str]]:
    score = 0
    reasons: list[str] = []
    text = " ".join(
        filter(None, [notes, enrichment_data.get("description"), " ".join(enrichment_data.get("signals", []))])
    ).lower()
    signals = enrichment_data.get("signals", [])
    verticals = set(enrichment_data.get("verticals", []))

    if lead_type == LeadType.agency:
        score += 3
        reasons.append("Agency lead can unlock multiple advertiser relationships.")
    elif lead_type == LeadType.brand:
        score += 2
        reasons.append("Direct brand lead.")

    if any("influencer" in signal or "creator" in signal or "media buying" in signal for signal in signals) or any(
        keyword in text for keyword in ["influencer", "creator", "media buying", "paid media"]
    ):
        score += 3
        reasons.append("Creator, influencer, or paid media buying signal.")

    if verticals & TARGET_VERTICALS:
        score += 2
        reasons.append(f"Relevant vertical signals: {', '.join(sorted(verticals & TARGET_VERTICALS))}.")

    if any(keyword in text for keyword in ["campaign", "sponsorship", "advertising", "brand partnership", "partners"]):
        score += 2
        reasons.append("Possible active campaign or partnership budget signal.")

    if source_contact and source_contact.lower() in WARM_SOURCE_NAMES:
        score += 2
        reasons.append(f"Warm internal/referral source: {source_contact}.")

    if duplicates:
        score -= 2
        reasons.append("Potential duplicate should be reviewed before outreach.")

    if score >= 7:
        return Priority.high, reasons
    if score >= 3:
        return Priority.medium, reasons
    return Priority.low, reasons or ["Limited fit signals found in V1 enrichment."]
