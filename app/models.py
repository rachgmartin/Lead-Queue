from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class LeadType(str, Enum):
    brand = "Brand"
    agency = "Agency"
    pr = "PR"
    other = "Other"


class Priority(str, Enum):
    high = "High"
    medium = "Medium"
    low = "Low"


class LeadStatus(str, Enum):
    new = "New"
    enriched = "Enriched"
    in_review = "In Review"
    active = "Active"
    dormant = "Dormant"
    closed = "Closed"


class LeadIntake(BaseModel):
    name: str | None = None
    website: str | None = None
    linkedin_url: str | None = None
    source: str | None = None
    source_contact: str | None = None
    notes: str | None = None
    created_by: str | None = "ISY MVP"
    raw_text: str | None = None


class DuplicateCandidate(BaseModel):
    id: UUID | str
    name: str | None = None
    domain: str | None = None
    website: str | None = None
    linkedin_url: str | None = None
    match_reasons: list[str] = Field(default_factory=list)
    confidence: str = "Medium"


class LeadDraft(BaseModel):
    id: UUID | str | None = None
    name: str
    type: LeadType
    website: str | None = None
    domain: str | None = None
    linkedin_url: str | None = None
    source: str | None = None
    source_contact: str | None = None
    priority: Priority
    status: LeadStatus = LeadStatus.enriched
    coverage: list[str] = Field(default_factory=list)
    notes: str | None = None
    enrichment_data: dict[str, Any] = Field(default_factory=dict)
    contacts: list[dict[str, Any]] = Field(default_factory=list)
    package_fit: dict[str, Any] = Field(default_factory=dict)
    duplicate_of: UUID | str | None = None
    hubspot_id: str | None = None
    next_followup_at: datetime | None = None
    created_by: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    duplicates: list[DuplicateCandidate] = Field(default_factory=list)
    review_prompt: str | None = None
    hubspot_payload: dict[str, Any] | None = None


class LeadConfirmation(BaseModel):
    status: LeadStatus = LeadStatus.in_review
    coverage: list[str] = Field(default_factory=list)
    notes: str | None = None
    priority: Priority | None = None
    package_fit: dict[str, Any] | None = None
    next_followup_at: datetime | None = None
    reviewer: str | None = None


class SponsorFindingStatus(str, Enum):
    new = "New"
    reviewed = "Reviewed"
    contacted = "Contacted"
    interested = "Interested"
    declined = "Declined"
    closed = "Closed"


class OutreachEmailStatus(str, Enum):
    draft = "Draft"
    ready = "Ready"
    sent = "Sent"
    replied = "Replied"
    bounced = "Bounced"


class SponsorFindingCreate(BaseModel):
    detected_brand: str
    sponsor_category: str | None = None
    scanned_creator_show: str
    brand_priority_score: int = 0
    recommended_package_fit: str | None = None
    why_pursue_this_brand: str | None = None
    suggested_next_action: str | None = None
    source_video_title: str | None = None
    source_video_url: str | None = None
    published_date: str | None = None
    sponsor_context_snippet: str | None = None
    promo_code_or_url: str | None = None
    scan_batch_id: str | None = None


class SponsorFindingRecord(BaseModel):
    id: UUID | str
    detected_brand: str
    sponsor_category: str | None = None
    scanned_creator_show: str
    brand_priority_score: int = 0
    recommended_package_fit: str | None = None
    why_pursue_this_brand: str | None = None
    suggested_next_action: str | None = None
    source_video_title: str | None = None
    source_video_url: str | None = None
    published_date: str | None = None
    sponsor_context_snippet: str | None = None
    promo_code_or_url: str | None = None
    status: SponsorFindingStatus = SponsorFindingStatus.new
    notes: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    converted_lead_id: UUID | str | None = None
    scan_batch_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SponsorFindingUpdate(BaseModel):
    status: SponsorFindingStatus | None = None
    notes: str | None = None
    reviewed_by: str | None = None


class SponsorFindingFilter(BaseModel):
    status: SponsorFindingStatus | None = None
    brand: str | None = None
    creator: str | None = None
    min_score: int | None = None


class OutreachEmailCreate(BaseModel):
    sponsor_finding_id: UUID | str | None = None
    lead_id: UUID | str | None = None
    recipient_name: str | None = None
    recipient_email: str | None = None
    recipient_company: str | None = None
    subject_line: str
    body_text: str
    template_context: dict[str, Any] = Field(default_factory=dict)
    created_by: str | None = None


class OutreachEmailRecord(BaseModel):
    id: UUID | str
    sponsor_finding_id: UUID | str | None = None
    lead_id: UUID | str | None = None
    recipient_name: str | None = None
    recipient_email: str | None = None
    recipient_company: str | None = None
    subject_line: str
    body_text: str
    template_context: dict[str, Any] = Field(default_factory=dict)
    status: OutreachEmailStatus = OutreachEmailStatus.draft
    sent_at: datetime | None = None
    sent_by: str | None = None
    created_by: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class OutreachEmailUpdate(BaseModel):
    subject_line: str | None = None
    body_text: str | None = None
    status: OutreachEmailStatus | None = None
    sent_by: str | None = None


class BrandContactCreate(BaseModel):
    brand_name: str
    contact_name: str | None = None
    contact_title: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    company_website: str | None = None
    source: str | None = None
    notes: str | None = None
    sponsor_finding_id: UUID | str | None = None
    lead_id: UUID | str | None = None
    created_by: str | None = None


class BrandContactRecord(BaseModel):
    id: UUID | str
    brand_name: str
    contact_name: str | None = None
    contact_title: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    company_website: str | None = None
    source: str | None = None
    notes: str | None = None
    sponsor_finding_id: UUID | str | None = None
    lead_id: UUID | str | None = None
    created_by: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class BrandContactUpdate(BaseModel):
    contact_name: str | None = None
    contact_title: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    company_website: str | None = None
    notes: str | None = None
