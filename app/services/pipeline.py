from __future__ import annotations

from app.models import LeadDraft, LeadIntake, LeadStatus
from app.services.classification import classify_lead
from app.services.coverage import suggest_coverage
from app.services.duplicates import find_duplicate_candidates
from app.services.enrichment import enrich_website, extract_signals, extract_verticals
from app.services.hubspot import prepare_hubspot_payload
from app.services.normalization import extract_domain, title_from_domain
from app.services.package_fit import recommend_package_fit
from app.services.parser import parse_intake
from app.services.repository import repository
from app.services.review import build_review_prompt
from app.services.scoring import score_priority


async def process_intake(intake: LeadIntake) -> LeadDraft:
    parsed = parse_intake(intake)
    if not parsed.name:
        parsed.name = title_from_domain(extract_domain(parsed.website)) or "Unknown Lead"

    duplicates = find_duplicate_candidates(parsed, repository.list_duplicate_source_rows())
    enrichment = await enrich_website(parsed.website)
    combined_context = " ".join(filter(None, [parsed.notes, parsed.source, parsed.source_contact]))
    enrichment["intake_signals"] = extract_signals(combined_context)
    enrichment["signals"] = sorted(set(enrichment.get("signals", [])) | set(enrichment["intake_signals"]))
    enrichment["verticals"] = sorted(set(enrichment.get("verticals", [])) | set(extract_verticals(combined_context)))

    lead_type = classify_lead(parsed.notes, enrichment)
    priority, score_reasons = score_priority(lead_type, parsed.notes, enrichment, parsed.source_contact, duplicates)
    enrichment["priority_reasons"] = score_reasons
    package_fit = recommend_package_fit(lead_type, parsed.notes, enrichment)
    coverage = suggest_coverage(lead_type, priority, bool(duplicates))

    lead = LeadDraft(
        name=parsed.name,
        type=lead_type,
        website=parsed.website,
        domain=extract_domain(parsed.website),
        linkedin_url=parsed.linkedin_url,
        source=parsed.source,
        source_contact=parsed.source_contact,
        priority=priority,
        status=LeadStatus.enriched,
        coverage=coverage,
        notes=parsed.notes,
        enrichment_data=enrichment,
        package_fit=package_fit,
        duplicate_of=duplicates[0].id if duplicates and duplicates[0].confidence == "High" else None,
        created_by=parsed.created_by,
        duplicates=duplicates,
    )
    lead.hubspot_payload = prepare_hubspot_payload(lead)
    lead.review_prompt = build_review_prompt(lead)

    saved = repository.create(lead)
    saved.duplicates = duplicates
    saved.hubspot_payload = prepare_hubspot_payload(saved)
    saved.review_prompt = build_review_prompt(saved)
    return saved
