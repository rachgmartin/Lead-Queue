from __future__ import annotations

from app.models import DuplicateCandidate, LeadIntake
from app.services.normalization import extract_domain, normalize_company_name


def find_duplicate_candidates(intake: LeadIntake, existing_rows: list[dict]) -> list[DuplicateCandidate]:
    normalized_name = normalize_company_name(intake.name)
    domain = extract_domain(intake.website)
    linkedin = (intake.linkedin_url or "").lower().strip()
    candidates: list[DuplicateCandidate] = []

    for row in existing_rows:
        reasons: list[str] = []
        row_name = normalize_company_name(row.get("name"))
        row_domain = extract_domain(row.get("domain") or row.get("website"))
        row_linkedin = (row.get("linkedin_url") or "").lower().strip()

        if normalized_name and row_name and normalized_name == row_name:
            reasons.append("company_name")
        elif normalized_name and row_name and (normalized_name in row_name or row_name in normalized_name):
            reasons.append("similar_company_name")

        if domain and row_domain and domain == row_domain:
            reasons.append("domain")

        if linkedin and row_linkedin and linkedin == row_linkedin:
            reasons.append("linkedin_url")

        if reasons:
            confidence = "High" if "domain" in reasons or "linkedin_url" in reasons else "Medium"
            candidates.append(
                DuplicateCandidate(
                    id=row.get("id"),
                    name=row.get("name"),
                    domain=row_domain,
                    website=row.get("website"),
                    linkedin_url=row.get("linkedin_url"),
                    match_reasons=reasons,
                    confidence=confidence,
                )
            )

    return candidates
