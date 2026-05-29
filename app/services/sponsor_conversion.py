from __future__ import annotations

from app.models import LeadDraft, LeadIntake, SponsorFindingRecord
from app.services.pipeline import process_intake
from app.services.sponsor_repository import sponsor_repository


async def convert_finding_to_lead(finding: SponsorFindingRecord) -> LeadDraft:
    notes = f"""Converted from Sponsor Scanner finding.

Brand: {finding.detected_brand}
Category: {finding.sponsor_category or 'Unknown'}
Detected via: {finding.scanned_creator_show}
Package Fit: {finding.recommended_package_fit or 'TBD'}

Why Pursue: {finding.why_pursue_this_brand or 'N/A'}

Source Video: {finding.source_video_title or 'N/A'}
Video URL: {finding.source_video_url or 'N/A'}

Context: {finding.sponsor_context_snippet or 'N/A'}

Finding Notes: {finding.notes or 'None'}"""

    intake = LeadIntake(
        name=finding.detected_brand,
        source="Sponsor Scanner",
        source_contact=finding.scanned_creator_show,
        notes=notes,
        created_by="Sponsor Conversion",
    )

    lead = await process_intake(intake)
    sponsor_repository.set_converted_lead(str(finding.id), str(lead.id))

    return lead
