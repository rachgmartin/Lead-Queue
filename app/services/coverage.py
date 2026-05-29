from __future__ import annotations

from app.models import LeadType, Priority


def suggest_coverage(lead_type: LeadType, priority: Priority, duplicate_found: bool) -> list[str]:
    coverage: list[str] = []

    if lead_type in {LeadType.agency, LeadType.pr}:
        coverage.extend(["Rachel", "Shelby"])
    elif lead_type == LeadType.brand:
        coverage.extend(["Shelby", "Rachel"])
    else:
        coverage.append("Rachel")

    if priority == Priority.high and "Davin" not in coverage:
        coverage.append("Davin")

    if duplicate_found and "Dimas" not in coverage:
        coverage.append("Dimas")

    return coverage
