from __future__ import annotations

from app.models import LeadDraft


def prepare_hubspot_payload(lead: LeadDraft) -> dict:
    return {
        "object": "company",
        "operation": "manual_review_only",
        "properties": {
            "name": lead.name,
            "domain": lead.domain,
            "website": lead.website,
            "linkedin_company_page": lead.linkedin_url,
            "lead_type": lead.type.value,
            "lead_priority": lead.priority.value,
            "lead_status": lead.status.value,
            "source": lead.source,
            "source_contact": lead.source_contact,
            "coverage": "; ".join(lead.coverage),
            "notes": lead.notes,
        },
        "do_not_send_automatically": True,
    }
