from __future__ import annotations

from app.models import LeadType
from app.services.enrichment import extract_signals


def classify_lead(notes: str | None, enrichment_data: dict) -> LeadType:
    text = " ".join(
        filter(
            None,
            [
                notes,
                enrichment_data.get("title"),
                enrichment_data.get("description"),
                " ".join(enrichment_data.get("signals", [])),
            ],
        )
    ).lower()
    signals = set(extract_signals(text)) | set(enrichment_data.get("signals", []))

    if any(signal.startswith("pr:") for signal in signals) or " pr " in f" {text} ":
        return LeadType.pr
    if any(signal.startswith("agency:") for signal in signals) or any(
        keyword in text for keyword in ["agency", "influencer buying", "creator buying", "media buying", "paid media"]
    ):
        return LeadType.agency
    if any(signal.startswith("brand:") for signal in signals):
        return LeadType.brand
    return LeadType.other
