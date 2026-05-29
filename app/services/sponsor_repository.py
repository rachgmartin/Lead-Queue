from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.config import settings
from app.models import (
    BrandContactCreate,
    BrandContactRecord,
    BrandContactUpdate,
    OutreachEmailCreate,
    OutreachEmailRecord,
    OutreachEmailUpdate,
    SponsorFindingCreate,
    SponsorFindingFilter,
    SponsorFindingRecord,
    SponsorFindingStatus,
    SponsorFindingUpdate,
)


class SponsorRepository:
    def __init__(self) -> None:
        self._supabase: Any | None = None
        self._findings_memory: dict[str, dict[str, Any]] = {}
        self._emails_memory: dict[str, dict[str, Any]] = {}
        self._contacts_memory: dict[str, dict[str, Any]] = {}
        if settings.supabase_url and settings.supabase_service_role_key:
            from supabase import create_client

            self._supabase = create_client(settings.supabase_url, settings.supabase_service_role_key)

    @property
    def using_supabase(self) -> bool:
        return self._supabase is not None

    def create_finding(self, finding: SponsorFindingCreate) -> SponsorFindingRecord:
        now = datetime.now(timezone.utc)
        payload = finding.model_dump(mode="json")
        payload["id"] = str(uuid4())
        payload["status"] = "New"
        payload["created_at"] = now.isoformat()
        payload["updated_at"] = now.isoformat()

        if self._supabase:
            response = self._supabase.table("sponsor_findings").insert(payload).execute()
            return SponsorFindingRecord(**response.data[0])

        self._findings_memory[payload["id"]] = payload
        return SponsorFindingRecord(**payload)

    def create_findings_batch(self, findings: list[SponsorFindingCreate], batch_id: str) -> list[SponsorFindingRecord]:
        results = []
        for finding in findings:
            finding_dict = finding.model_dump()
            finding_dict["scan_batch_id"] = batch_id
            results.append(self.create_finding(SponsorFindingCreate(**finding_dict)))
        return results

    def get_finding(self, finding_id: str) -> SponsorFindingRecord | None:
        if self._supabase:
            response = self._supabase.table("sponsor_findings").select("*").eq("id", finding_id).maybe_single().execute()
            return SponsorFindingRecord(**response.data) if response.data else None
        row = self._findings_memory.get(finding_id)
        return SponsorFindingRecord(**row) if row else None

    def list_findings(
        self,
        filter_criteria: SponsorFindingFilter | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[SponsorFindingRecord]:
        if self._supabase:
            query = self._supabase.table("sponsor_findings").select("*")
            if filter_criteria:
                if filter_criteria.status:
                    query = query.eq("status", filter_criteria.status.value)
                if filter_criteria.brand:
                    query = query.ilike("detected_brand", f"%{filter_criteria.brand}%")
                if filter_criteria.creator:
                    query = query.ilike("scanned_creator_show", f"%{filter_criteria.creator}%")
                if filter_criteria.min_score:
                    query = query.gte("brand_priority_score", filter_criteria.min_score)
            query = query.order("brand_priority_score", desc=True).range(offset, offset + limit - 1)
            response = query.execute()
            return [SponsorFindingRecord(**row) for row in response.data]

        rows = list(self._findings_memory.values())
        if filter_criteria:
            if filter_criteria.status:
                rows = [r for r in rows if r.get("status") == filter_criteria.status.value]
            if filter_criteria.brand:
                rows = [r for r in rows if filter_criteria.brand.lower() in r.get("detected_brand", "").lower()]
            if filter_criteria.creator:
                rows = [r for r in rows if filter_criteria.creator.lower() in r.get("scanned_creator_show", "").lower()]
            if filter_criteria.min_score:
                rows = [r for r in rows if r.get("brand_priority_score", 0) >= filter_criteria.min_score]
        rows.sort(key=lambda r: r.get("brand_priority_score", 0), reverse=True)
        return [SponsorFindingRecord(**row) for row in rows[offset : offset + limit]]

    def update_finding(self, finding_id: str, update: SponsorFindingUpdate) -> SponsorFindingRecord | None:
        now = datetime.now(timezone.utc).isoformat()
        payload = update.model_dump(mode="json", exclude_none=True)
        payload["updated_at"] = now
        if update.status and update.status != SponsorFindingStatus.new:
            payload["reviewed_at"] = now

        if self._supabase:
            response = self._supabase.table("sponsor_findings").update(payload).eq("id", finding_id).execute()
            return SponsorFindingRecord(**response.data[0]) if response.data else None

        if finding_id not in self._findings_memory:
            return None
        self._findings_memory[finding_id].update(payload)
        return SponsorFindingRecord(**self._findings_memory[finding_id])

    def set_converted_lead(self, finding_id: str, lead_id: str) -> SponsorFindingRecord | None:
        now = datetime.now(timezone.utc).isoformat()
        payload = {"converted_lead_id": lead_id, "status": "Contacted", "updated_at": now}

        if self._supabase:
            response = self._supabase.table("sponsor_findings").update(payload).eq("id", finding_id).execute()
            return SponsorFindingRecord(**response.data[0]) if response.data else None

        if finding_id not in self._findings_memory:
            return None
        self._findings_memory[finding_id].update(payload)
        return SponsorFindingRecord(**self._findings_memory[finding_id])

    def create_email(self, email: OutreachEmailCreate) -> OutreachEmailRecord:
        now = datetime.now(timezone.utc)
        payload = email.model_dump(mode="json")
        payload["id"] = str(uuid4())
        payload["status"] = "Draft"
        payload["created_at"] = now.isoformat()
        payload["updated_at"] = now.isoformat()

        if self._supabase:
            response = self._supabase.table("outreach_emails").insert(payload).execute()
            return OutreachEmailRecord(**response.data[0])

        self._emails_memory[payload["id"]] = payload
        return OutreachEmailRecord(**payload)

    def get_email(self, email_id: str) -> OutreachEmailRecord | None:
        if self._supabase:
            response = self._supabase.table("outreach_emails").select("*").eq("id", email_id).maybe_single().execute()
            return OutreachEmailRecord(**response.data) if response.data else None
        row = self._emails_memory.get(email_id)
        return OutreachEmailRecord(**row) if row else None

    def list_emails_for_finding(self, finding_id: str) -> list[OutreachEmailRecord]:
        if self._supabase:
            response = self._supabase.table("outreach_emails").select("*").eq("sponsor_finding_id", finding_id).execute()
            return [OutreachEmailRecord(**row) for row in response.data]
        rows = [r for r in self._emails_memory.values() if r.get("sponsor_finding_id") == finding_id]
        return [OutreachEmailRecord(**row) for row in rows]

    def update_email(self, email_id: str, update: OutreachEmailUpdate) -> OutreachEmailRecord | None:
        now = datetime.now(timezone.utc).isoformat()
        payload = update.model_dump(mode="json", exclude_none=True)
        payload["updated_at"] = now
        if update.status and update.status.value == "Sent":
            payload["sent_at"] = now

        if self._supabase:
            response = self._supabase.table("outreach_emails").update(payload).eq("id", email_id).execute()
            return OutreachEmailRecord(**response.data[0]) if response.data else None

        if email_id not in self._emails_memory:
            return None
        self._emails_memory[email_id].update(payload)
        return OutreachEmailRecord(**self._emails_memory[email_id])

    def create_contact(self, contact: BrandContactCreate) -> BrandContactRecord:
        now = datetime.now(timezone.utc)
        payload = contact.model_dump(mode="json")
        payload["id"] = str(uuid4())
        payload["created_at"] = now.isoformat()
        payload["updated_at"] = now.isoformat()

        if self._supabase:
            response = self._supabase.table("brand_contacts").insert(payload).execute()
            return BrandContactRecord(**response.data[0])

        self._contacts_memory[payload["id"]] = payload
        return BrandContactRecord(**payload)

    def get_contact(self, contact_id: str) -> BrandContactRecord | None:
        if self._supabase:
            response = self._supabase.table("brand_contacts").select("*").eq("id", contact_id).maybe_single().execute()
            return BrandContactRecord(**response.data) if response.data else None
        row = self._contacts_memory.get(contact_id)
        return BrandContactRecord(**row) if row else None

    def list_contacts(
        self,
        brand: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[BrandContactRecord]:
        if self._supabase:
            query = self._supabase.table("brand_contacts").select("*")
            if brand:
                query = query.ilike("brand_name", f"%{brand}%")
            query = query.order("brand_name").range(offset, offset + limit - 1)
            response = query.execute()
            return [BrandContactRecord(**row) for row in response.data]

        rows = list(self._contacts_memory.values())
        if brand:
            rows = [r for r in rows if brand.lower() in r.get("brand_name", "").lower()]
        rows.sort(key=lambda r: r.get("brand_name", "").lower())
        return [BrandContactRecord(**row) for row in rows[offset : offset + limit]]

    def list_contacts_for_finding(self, finding_id: str) -> list[BrandContactRecord]:
        if self._supabase:
            response = self._supabase.table("brand_contacts").select("*").eq("sponsor_finding_id", finding_id).execute()
            return [BrandContactRecord(**row) for row in response.data]
        rows = [r for r in self._contacts_memory.values() if r.get("sponsor_finding_id") == finding_id]
        return [BrandContactRecord(**row) for row in rows]

    def update_contact(self, contact_id: str, update: BrandContactUpdate) -> BrandContactRecord | None:
        now = datetime.now(timezone.utc).isoformat()
        payload = update.model_dump(mode="json", exclude_none=True)
        payload["updated_at"] = now

        if self._supabase:
            response = self._supabase.table("brand_contacts").update(payload).eq("id", contact_id).execute()
            return BrandContactRecord(**response.data[0]) if response.data else None

        if contact_id not in self._contacts_memory:
            return None
        self._contacts_memory[contact_id].update(payload)
        return BrandContactRecord(**self._contacts_memory[contact_id])

    def delete_contact(self, contact_id: str) -> bool:
        if self._supabase:
            self._supabase.table("brand_contacts").delete().eq("id", contact_id).execute()
            return True

        if contact_id in self._contacts_memory:
            del self._contacts_memory[contact_id]
            return True
        return False


sponsor_repository = SponsorRepository()
