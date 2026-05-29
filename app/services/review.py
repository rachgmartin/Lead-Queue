from __future__ import annotations

from app.models import LeadDraft


def build_review_prompt(lead: LeadDraft) -> str:
    description = lead.enrichment_data.get("description") or "No website description found yet"
    signals = lead.enrichment_data.get("signals", [])
    signal_text = ", ".join(signals[:5]) if signals else "limited V1 signals"
    duplicate_text = ""
    if lead.duplicates:
        duplicate_text = f"\nPotential duplicate: {lead.duplicates[0].name or lead.duplicates[0].domain} ({lead.duplicates[0].confidence})."

    packages = ", ".join(item["package"] for item in lead.package_fit.get("recommendations", []))
    coverage = ", ".join(lead.coverage)

    return (
        f"{lead.name} — {lead.type.value.lower()} lead. {description}\n"
        f"Signals: {signal_text}.\n"
        f"Source: {lead.source_contact or lead.source or 'not provided'}.\n"
        f"Suggested priority: {lead.priority.value}.\n"
        f"Suggested fit: {packages}.\n"
        f"Coverage suggestion: {coverage}.\n"
        f"{duplicate_text}\n"
        "Human review required before HubSpot push or outreach."
    ).strip()
