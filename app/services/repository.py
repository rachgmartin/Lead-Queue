from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.config import settings
from app.models import LeadConfirmation, LeadDraft


class LeadRepository:
    def __init__(self) -> None:
        self._supabase: Any | None = None
        self._memory: dict[str, dict[str, Any]] = {}
        if settings.supabase_url and settings.supabase_service_role_key:
            from supabase import create_client

            self._supabase = create_client(settings.supabase_url, settings.supabase_service_role_key)

    @property
    def using_supabase(self) -> bool:
        return self._supabase is not None

    def list_duplicate_source_rows(self) -> list[dict[str, Any]]:
        if self._supabase:
            response = self._supabase.table("leads").select("id,name,domain,website,linkedin_url").limit(1000).execute()
            return response.data or []
        return list(self._memory.values())

    def create(self, lead: LeadDraft) -> LeadDraft:
        now = datetime.now(timezone.utc)
        payload = lead.model_dump(mode="json", exclude={"duplicates", "review_prompt", "hubspot_payload"})
        payload["id"] = payload.get("id") or str(uuid4())
        payload["created_at"] = payload.get("created_at") or now.isoformat()
        payload["updated_at"] = now.isoformat()

        if self._supabase:
            response = self._supabase.table("leads").insert(payload).execute()
            return LeadDraft(**response.data[0])

        self._memory[payload["id"]] = payload
        return LeadDraft(**payload)

    def get(self, lead_id: str) -> LeadDraft | None:
        if self._supabase:
            response = self._supabase.table("leads").select("*").eq("id", lead_id).maybe_single().execute()
            return LeadDraft(**response.data) if response.data else None
        row = self._memory.get(lead_id)
        return LeadDraft(**row) if row else None

    def update_confirmation(self, lead_id: str, confirmation: LeadConfirmation) -> LeadDraft | None:
        now = datetime.now(timezone.utc).isoformat()
        payload = confirmation.model_dump(mode="json", exclude_none=True)
        payload["updated_at"] = now

        if self._supabase:
            response = self._supabase.table("leads").update(payload).eq("id", lead_id).execute()
            return LeadDraft(**response.data[0]) if response.data else None

        if lead_id not in self._memory:
            return None
        self._memory[lead_id].update(payload)
        return LeadDraft(**self._memory[lead_id])


repository = LeadRepository()
