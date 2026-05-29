from __future__ import annotations

from app.models import SponsorFindingRecord


def generate_outreach_email(
    finding: SponsorFindingRecord,
    template_type: str = "intro",
    sender_name: str = "DeFranco Media Sales",
) -> dict:
    brand = finding.detected_brand
    creator = finding.scanned_creator_show
    category = finding.sponsor_category or "your industry"
    package_fit = finding.recommended_package_fit or "our media properties"
    why_pursue = finding.why_pursue_this_brand or ""

    template_context = {
        "brand": brand,
        "creator": creator,
        "category": category,
        "package_fit": package_fit,
        "why_pursue": why_pursue,
        "priority_score": finding.brand_priority_score,
        "template_type": template_type,
    }

    if template_type == "intro":
        subject_line = f"Partnership opportunity: {brand} x DeFranco Media"
        body_text = f"""Hi there,

I noticed that {brand} has been sponsoring {creator} in the {category} space, and I wanted to reach out about a potential partnership with DeFranco Media.

Our audience of 6M+ across Philip DeFranco Show, Morning Deep Dive, and our newsletter aligns well with brands like yours. Based on your sponsorship activity, I think {package_fit} could be a great fit.

{_get_package_description(package_fit)}

Would you be open to a quick call to discuss how we might work together?

Best,
{sender_name}

---
This email was drafted for human review. No automated sending."""

    elif template_type == "follow_up":
        subject_line = f"Following up: {brand} x DeFranco Media"
        body_text = f"""Hi there,

I wanted to follow up on my previous email about a potential partnership between {brand} and DeFranco Media.

Given your sponsorship presence in the {category} space with creators like {creator}, I think there's real alignment with our audience.

Happy to share a media kit or jump on a quick call whenever works for you.

Best,
{sender_name}

---
This email was drafted for human review. No automated sending."""

    elif template_type == "warm_intro":
        subject_line = f"{brand} + DeFranco Media - Quick intro"
        body_text = f"""Hi there,

Quick note - I saw {brand}'s sponsorship with {creator} and immediately thought of the DeFranco audience.

We've worked with similar {category} brands and consistently deliver strong engagement across our shows and newsletter.

I'd love to share some case studies if you're interested in exploring a partnership.

Best,
{sender_name}

---
This email was drafted for human review. No automated sending."""

    else:
        subject_line = f"Sponsorship inquiry: {brand} x DeFranco Media"
        body_text = f"""Hi there,

I'm reaching out from DeFranco Media about a potential sponsorship opportunity.

We noticed {brand}'s presence in the {category} space and think there could be great alignment with our audience.

Would you be open to a conversation?

Best,
{sender_name}

---
This email was drafted for human review. No automated sending."""

    return {
        "subject_line": subject_line,
        "body_text": body_text,
        "template_context": template_context,
    }


def _get_package_description(package_fit: str) -> str:
    descriptions = {
        "Full DeFranco Media package": "Our full package includes integration across PDS, Morning Deep Dive, Crashing Out, and our Daily Dip newsletter - perfect for brands looking for maximum reach and multi-touchpoint engagement.",
        "Full DeFranco Media": "Our full package includes integration across PDS, Morning Deep Dive, Crashing Out, and our Daily Dip newsletter - perfect for brands looking for maximum reach and multi-touchpoint engagement.",
        "PDS + Morning Deep Dive": "The PDS + Morning Deep Dive combination reaches our core news-engaged audience with both daily and deep-dive content formats.",
        "PDS main show": "The Philip DeFranco Show reaches millions of engaged viewers who trust Phil's take on news and current events.",
        "Single show sponsorship": "We offer targeted single-show sponsorships that let you test the waters with our audience.",
        "Watchlist for future outreach": "While the timing may not be perfect right now, I'd love to stay in touch for future opportunities.",
    }
    return descriptions.get(package_fit, "I'd be happy to discuss which of our properties would be the best fit.")


def get_available_templates() -> list[dict]:
    return [
        {"id": "intro", "name": "Introduction", "description": "First outreach to a new brand contact"},
        {"id": "follow_up", "name": "Follow-up", "description": "Follow-up after initial outreach"},
        {"id": "warm_intro", "name": "Warm Introduction", "description": "Shorter, more casual intro"},
        {"id": "generic", "name": "Generic", "description": "Basic sponsorship inquiry"},
    ]
