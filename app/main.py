from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.models import (
    BrandContactCreate,
    BrandContactUpdate,
    LeadConfirmation,
    LeadIntake,
    OutreachEmailCreate,
    OutreachEmailUpdate,
    SponsorFindingFilter,
    SponsorFindingStatus,
    SponsorFindingUpdate,
)

UI_VERSION = "2026-05-21-transcript-scan"

app = FastAPI(
    title="ISY Lead Queue",
    description="Human-in-the-loop Slack-ready sales intelligence queue for DeFranco Media GTM leads.",
    version="0.1.0",
)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def home_dashboard(request: Request) -> HTMLResponse:
    from app.services.repository import repository
    from app.services.sponsor_repository import sponsor_repository

    return HTMLResponse(_home_dashboard_html(repository.using_supabase, sponsor_repository.using_supabase))


@app.get("/lead-queue", response_class=HTMLResponse)
async def lead_queue(request: Request) -> HTMLResponse:
    from app.services.repository import repository

    return HTMLResponse(_lead_queue_html(repository.using_supabase))


@app.post("/leads/intake", response_class=HTMLResponse)
async def intake_form(
    request: Request,
    raw_text: Annotated[str | None, Form()] = None,
    name: Annotated[str | None, Form()] = None,
    website: Annotated[str | None, Form()] = None,
    linkedin_url: Annotated[str | None, Form()] = None,
    source: Annotated[str | None, Form()] = None,
    source_contact: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
    created_by: Annotated[str | None, Form()] = "Web Form",
) -> HTMLResponse:
    from app.services.pipeline import process_intake

    lead = await process_intake(
        LeadIntake(
            raw_text=raw_text,
            name=name,
            website=website,
            linkedin_url=linkedin_url,
            source=source,
            source_contact=source_contact,
            notes=notes,
            created_by=created_by,
        )
    )
    return HTMLResponse(_review_html(lead))


@app.post("/api/leads/intake")
async def intake_api(intake: LeadIntake) -> dict:
    from app.services.pipeline import process_intake

    lead = await process_intake(intake)
    return lead.model_dump(mode="json")


@app.get("/sponsor-scanner", response_class=HTMLResponse)
async def sponsor_scanner(request: Request) -> HTMLResponse:
    return HTMLResponse(_sponsor_scanner_html(bool(settings.youtube_api_key)))


@app.post("/sponsor-scanner/run", response_class=HTMLResponse)
async def sponsor_scanner_run(
    request: Request,
) -> HTMLResponse:
    form = await request.form()
    creator_csv = form.get("creator_csv")
    creators = None
    if creator_csv and hasattr(creator_csv, "filename") and creator_csv.filename:
        from app.services.sponsor_scanner.csv_io import parse_creators_csv

        file_content = await creator_csv.read()
        content = file_content.decode("utf-8-sig") if file_content else ""
        if content.strip():
            creators = parse_creators_csv(content)

    if not creators:
        from app.services.sponsor_scanner.csv_io import read_creators_csv

        creators = read_creators_csv("data/target_shows.csv")

    from app.services.sponsor_scanner.csv_io import findings_to_csv
    from app.services.sponsor_scanner.scanner import scan_creators

    findings = await scan_creators(creators)
    output_name = f"sponsor_signal_findings_{int(time.time())}.csv"
    output_path = Path(settings.sponsor_scanner_output_dir) / output_name
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(findings_to_csv(findings), encoding="utf-8")

    from app.models import SponsorFindingCreate
    from app.services.sponsor_repository import sponsor_repository

    batch_id = f"scan_{int(time.time())}"
    for finding in findings:
        try:
            sponsor_repository.create_finding(
                SponsorFindingCreate(
                    detected_brand=finding.detected_brand,
                    sponsor_category=finding.sponsor_category,
                    scanned_creator_show=finding.scanned_creator_show,
                    brand_priority_score=finding.brand_priority_score,
                    recommended_package_fit=finding.recommended_package_fit,
                    why_pursue_this_brand=finding.why_pursue_this_brand,
                    suggested_next_action=finding.suggested_next_action,
                    source_video_title=finding.source_video_title,
                    source_video_url=finding.source_video_url,
                    published_date=finding.published_date,
                    sponsor_context_snippet=finding.sponsor_context_snippet,
                    promo_code_or_url=finding.promo_code_or_url,
                    scan_batch_id=batch_id,
                )
            )
        except Exception as e:
            print(f"Error persisting finding {finding.detected_brand}: {e}")

    return HTMLResponse(_sponsor_results_html(findings, output_name))


@app.post("/api/sponsor-scanner/run")
async def sponsor_scanner_api(creator_csv: UploadFile | None = None) -> dict:
    if creator_csv and creator_csv.filename:
        from app.services.sponsor_scanner.csv_io import parse_creators_csv

        content = (await creator_csv.read()).decode("utf-8-sig")
        creators = parse_creators_csv(content)
    else:
        from app.services.sponsor_scanner.csv_io import read_creators_csv

        creators = read_creators_csv("data/target_shows.csv")
    from app.services.sponsor_scanner.scanner import scan_creators

    findings = await scan_creators(creators)
    return {
        "count": len(findings),
        "findings": [finding.__dict__ for finding in findings],
        "message": "Sponsor signals generated for human review. No outreach or CRM push was sent.",
    }


@app.get("/sponsor-scanner/download/{output_name}")
async def sponsor_scanner_download(output_name: str) -> PlainTextResponse:
    safe_name = Path(output_name).name
    output_path = Path(settings.sponsor_scanner_output_dir) / safe_name
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output CSV not found")
    return PlainTextResponse(
        output_path.read_text(encoding="utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@app.get("/api/leads/{lead_id}")
async def get_lead(lead_id: str) -> dict:
    from app.services.hubspot import prepare_hubspot_payload
    from app.services.repository import repository

    lead = repository.get(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.hubspot_payload = prepare_hubspot_payload(lead)
    return lead.model_dump(mode="json")


@app.post("/api/leads/{lead_id}/confirm")
async def confirm_lead(lead_id: str, confirmation: LeadConfirmation) -> dict:
    from app.services.hubspot import prepare_hubspot_payload
    from app.services.repository import repository

    lead = repository.update_confirmation(lead_id, confirmation)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.hubspot_payload = prepare_hubspot_payload(lead)
    return {
        "lead": lead.model_dump(mode="json"),
        "hubspot_payload": lead.hubspot_payload,
        "message": "Lead confirmed for human follow-up. HubSpot payload prepared but not sent.",
    }


@app.get("/api/leads/{lead_id}/hubspot-payload")
async def hubspot_payload(lead_id: str) -> dict:
    from app.services.hubspot import prepare_hubspot_payload
    from app.services.repository import repository

    lead = repository.get(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return prepare_hubspot_payload(lead)


@app.post("/api/slack/command")
async def slack_command(
    request: Request,
    x_slack_signature: Annotated[str | None, Header(alias="X-Slack-Signature")] = None,
    x_slack_request_timestamp: Annotated[str | None, Header(alias="X-Slack-Request-Timestamp")] = None,
) -> JSONResponse:
    body = await request.body()
    _verify_slack_request(body, x_slack_signature, x_slack_request_timestamp)
    form = await request.form()
    text = str(form.get("text") or "")
    user_name = str(form.get("user_name") or form.get("user_id") or "Slack")

    from app.services.pipeline import process_intake

    lead = await process_intake(LeadIntake(raw_text=text, created_by=user_name, source="Slack slash command"))
    return JSONResponse(_slack_review_response(lead))


@app.post("/api/slack/events")
async def slack_events(request: Request) -> JSONResponse:
    payload = await request.json()
    if payload.get("type") == "url_verification":
        return JSONResponse({"challenge": payload.get("challenge")})
    return JSONResponse({"ok": True, "message": "Event received. Configure event parsing after Slack app install."})


@app.get("/health")
async def health() -> dict:
    from app.services.repository import repository

    return {
        "ok": True,
        "app": "ISY Lead Queue",
        "supabase_configured": repository.using_supabase,
    }


@app.get("/sponsor-tracking", response_class=HTMLResponse)
async def sponsor_tracking(request: Request) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    status = request.query_params.get("status")
    brand = request.query_params.get("brand")
    creator = request.query_params.get("creator")

    filter_criteria = SponsorFindingFilter(
        status=SponsorFindingStatus(status) if status else None,
        brand=brand if brand else None,
        creator=creator if creator else None,
    )

    findings = sponsor_repository.list_findings(filter_criteria=filter_criteria, limit=50)
    return HTMLResponse(_sponsor_tracking_html(findings, filter_criteria))


@app.get("/sponsor-tracking/{finding_id}", response_class=HTMLResponse)
async def sponsor_finding_detail(finding_id: str, request: Request) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    emails = sponsor_repository.list_emails_for_finding(finding_id)
    return HTMLResponse(_sponsor_finding_detail_html(finding, emails))


@app.post("/sponsor-tracking/{finding_id}/update", response_class=HTMLResponse)
async def update_sponsor_finding_form(
    finding_id: str,
    request: Request,
    status: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
    reviewed_by: Annotated[str | None, Form()] = None,
) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    update = SponsorFindingUpdate(
        status=SponsorFindingStatus(status) if status else None,
        notes=notes,
        reviewed_by=reviewed_by,
    )
    finding = sponsor_repository.update_finding(finding_id, update)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    emails = sponsor_repository.list_emails_for_finding(finding_id)
    return HTMLResponse(_sponsor_finding_detail_html(finding, emails))


@app.post("/sponsor-tracking/{finding_id}/generate-email", response_class=HTMLResponse)
async def generate_email_for_finding(
    finding_id: str,
    request: Request,
    template_type: Annotated[str, Form()] = "intro",
) -> HTMLResponse:
    from app.services.email_templates import generate_outreach_email
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    email_data = generate_outreach_email(finding, template_type=template_type)
    email = sponsor_repository.create_email(
        OutreachEmailCreate(
            sponsor_finding_id=finding_id,
            recipient_company=finding.detected_brand,
            **email_data,
        )
    )

    return HTMLResponse(_email_draft_html(finding, email))


@app.post("/sponsor-tracking/{finding_id}/convert-to-lead", response_class=HTMLResponse)
async def convert_to_lead_form(finding_id: str, request: Request) -> HTMLResponse:
    from app.services.sponsor_conversion import convert_finding_to_lead
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    lead = await convert_finding_to_lead(finding)
    return HTMLResponse(_conversion_success_html(finding, lead))


@app.get("/api/sponsor-findings")
async def list_sponsor_findings(
    status: str | None = None,
    brand: str | None = None,
    creator: str | None = None,
    min_score: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    filter_criteria = SponsorFindingFilter(
        status=SponsorFindingStatus(status) if status else None,
        brand=brand,
        creator=creator,
        min_score=min_score,
    )
    findings = sponsor_repository.list_findings(filter_criteria, limit=limit, offset=offset)
    return {
        "findings": [f.model_dump(mode="json") for f in findings],
        "count": len(findings),
    }


@app.get("/api/sponsor-findings/{finding_id}")
async def get_sponsor_finding(finding_id: str) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")
    return finding.model_dump(mode="json")


@app.patch("/api/sponsor-findings/{finding_id}")
async def update_sponsor_finding(finding_id: str, update: SponsorFindingUpdate) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.update_finding(finding_id, update)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")
    return finding.model_dump(mode="json")


@app.post("/api/sponsor-findings/{finding_id}/convert")
async def convert_finding_to_lead_api(finding_id: str) -> dict:
    from app.services.sponsor_conversion import convert_finding_to_lead
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    lead = await convert_finding_to_lead(finding)
    return {
        "finding": finding.model_dump(mode="json"),
        "lead": lead.model_dump(mode="json"),
        "message": "Finding converted to lead. Human review required before outreach.",
    }


@app.post("/api/sponsor-findings/{finding_id}/generate-email")
async def generate_email_api(finding_id: str, template_type: str = "intro") -> dict:
    from app.services.email_templates import generate_outreach_email
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    email_data = generate_outreach_email(finding, template_type=template_type)
    email = sponsor_repository.create_email(
        OutreachEmailCreate(
            sponsor_finding_id=finding_id,
            recipient_company=finding.detected_brand,
            **email_data,
        )
    )

    return {
        "email": email.model_dump(mode="json"),
        "message": "Email draft generated. Human review required before sending.",
    }


@app.post("/api/outreach-emails")
async def create_outreach_email(email: OutreachEmailCreate) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    created = sponsor_repository.create_email(email)
    return created.model_dump(mode="json")


@app.get("/api/outreach-emails/{email_id}")
async def get_outreach_email(email_id: str) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    email = sponsor_repository.get_email(email_id)
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")
    return email.model_dump(mode="json")


@app.patch("/api/outreach-emails/{email_id}")
async def update_outreach_email(email_id: str, update: OutreachEmailUpdate) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    email = sponsor_repository.update_email(email_id, update)
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")
    return email.model_dump(mode="json")


@app.get("/contacts", response_class=HTMLResponse)
async def contacts_directory(request: Request) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    brand = request.query_params.get("brand")
    contacts = sponsor_repository.list_contacts(brand=brand, limit=100)
    return HTMLResponse(_contacts_directory_html(contacts, brand or ""))


@app.get("/contacts/{contact_id}", response_class=HTMLResponse)
async def contact_detail(contact_id: str, request: Request) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    contact = sponsor_repository.get_contact(contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    return HTMLResponse(_contact_detail_html(contact))


@app.post("/contacts/add", response_class=HTMLResponse)
async def add_contact_form(
    request: Request,
    brand_name: Annotated[str, Form()],
    contact_name: Annotated[str | None, Form()] = None,
    contact_title: Annotated[str | None, Form()] = None,
    email: Annotated[str | None, Form()] = None,
    phone: Annotated[str | None, Form()] = None,
    linkedin_url: Annotated[str | None, Form()] = None,
    company_website: Annotated[str | None, Form()] = None,
    source: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
    sponsor_finding_id: Annotated[str | None, Form()] = None,
    created_by: Annotated[str | None, Form()] = None,
) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    contact = sponsor_repository.create_contact(
        BrandContactCreate(
            brand_name=brand_name,
            contact_name=contact_name,
            contact_title=contact_title,
            email=email,
            phone=phone,
            linkedin_url=linkedin_url,
            company_website=company_website,
            source=source,
            notes=notes,
            sponsor_finding_id=sponsor_finding_id if sponsor_finding_id else None,
            created_by=created_by,
        )
    )
    return HTMLResponse(_contact_added_html(contact))


@app.post("/contacts/{contact_id}/update", response_class=HTMLResponse)
async def update_contact_form(
    contact_id: str,
    request: Request,
    contact_name: Annotated[str | None, Form()] = None,
    contact_title: Annotated[str | None, Form()] = None,
    email: Annotated[str | None, Form()] = None,
    phone: Annotated[str | None, Form()] = None,
    linkedin_url: Annotated[str | None, Form()] = None,
    company_website: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    contact = sponsor_repository.update_contact(
        contact_id,
        BrandContactUpdate(
            contact_name=contact_name,
            contact_title=contact_title,
            email=email,
            phone=phone,
            linkedin_url=linkedin_url,
            company_website=company_website,
            notes=notes,
        ),
    )
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    return HTMLResponse(_contact_detail_html(contact))


@app.get("/contacts/add-for-finding/{finding_id}", response_class=HTMLResponse)
async def add_contact_for_finding(finding_id: str, request: Request) -> HTMLResponse:
    from app.services.sponsor_repository import sponsor_repository

    finding = sponsor_repository.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")
    return HTMLResponse(_add_contact_form_html(finding))


@app.get("/api/contacts")
async def list_contacts_api(brand: str | None = None, limit: int = 100, offset: int = 0) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    contacts = sponsor_repository.list_contacts(brand=brand, limit=limit, offset=offset)
    return {
        "contacts": [c.model_dump(mode="json") for c in contacts],
        "count": len(contacts),
    }


@app.get("/api/contacts/{contact_id}")
async def get_contact_api(contact_id: str) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    contact = sponsor_repository.get_contact(contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    return contact.model_dump(mode="json")


@app.post("/api/contacts")
async def create_contact_api(contact: BrandContactCreate) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    created = sponsor_repository.create_contact(contact)
    return created.model_dump(mode="json")


@app.patch("/api/contacts/{contact_id}")
async def update_contact_api(contact_id: str, update: BrandContactUpdate) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    contact = sponsor_repository.update_contact(contact_id, update)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    return contact.model_dump(mode="json")


@app.delete("/api/contacts/{contact_id}")
async def delete_contact_api(contact_id: str) -> dict:
    from app.services.sponsor_repository import sponsor_repository

    success = sponsor_repository.delete_contact(contact_id)
    if not success:
        raise HTTPException(status_code=404, detail="Contact not found")
    return {"message": "Contact deleted"}


def _verify_slack_request(body: bytes, signature: str | None, timestamp: str | None) -> None:
    if not settings.slack_signing_secret:
        return
    if not signature or not timestamp:
        raise HTTPException(status_code=401, detail="Missing Slack signature")
    if abs(time.time() - int(timestamp)) > 60 * 5:
        raise HTTPException(status_code=401, detail="Stale Slack request")

    base = f"v0:{timestamp}:{body.decode()}".encode()
    digest = hmac.new(settings.slack_signing_secret.encode(), base, hashlib.sha256).hexdigest()
    expected = f"v0={digest}"
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid Slack signature")


def _slack_review_response(lead) -> dict:
    blocks = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{lead.name}* — {lead.type.value} lead"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": lead.review_prompt}},
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Priority:*\n{lead.priority.value}"},
                {"type": "mrkdwn", "text": f"*Coverage:*\n{', '.join(lead.coverage)}"},
                {"type": "mrkdwn", "text": f"*Domain:*\n{lead.domain or 'n/a'}"},
                {"type": "mrkdwn", "text": f"*Status:*\n{lead.status.value}"},
            ],
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Review in ISY"},
                    "url": f"{settings.app_base_url}/api/leads/{lead.id}",
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "HubSpot payload"},
                    "url": f"{settings.app_base_url}/api/leads/{lead.id}/hubspot-payload",
                },
            ],
        },
    ]
    return {
        "response_type": "ephemeral",
        "text": lead.review_prompt,
        "blocks": blocks,
    }


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{_esc(title)}</title>
    <link rel="stylesheet" href="/static/styles.css?v={UI_VERSION}" />
  </head>
  <body class="ui-refresh">{body}</body>
</html>"""


def _home_dashboard_html(lead_supabase: bool, sponsor_supabase: bool) -> str:
    lead_status = "Connected" if lead_supabase else "Local"
    sponsor_status = "Connected" if sponsor_supabase else "Local"
    return _page(
        "DeFranco Media GTM Dashboard",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow">DeFranco Media</p><h1>GTM Dashboard</h1></div>
    <span class="status">UI refreshed</span>
  </section>
  <section class="hero-panel">
    <div>
      <p class="eyebrow">Sponsor intelligence workspace</p>
      <h2>Find sponsor signals, review leads, and keep GTM coverage moving.</h2>
      <p>Start with the Sponsor Scanner for transcript-aware YouTube monitoring, then review brands in Sponsor Tracking before any outreach.</p>
    </div>
    <div class="hero-metrics">
      <div><span>Scanner Mode</span><strong>YouTube API</strong></div>
      <div><span>Lead Queue</span><strong>{lead_status}</strong></div>
      <div><span>Human Review</span><strong>Required</strong></div>
    </div>
  </section>
  <section class="panel">
    <h2>Modules</h2>
    <div class="dashboard-grid">
      <a class="dashboard-card" href="/lead-queue">
        <h3>Lead Queue</h3>
        <p>Process incoming leads, enrich data, and prepare HubSpot payloads.</p>
        <span class="status">{lead_status}</span>
      </a>
      <a class="dashboard-card" href="/sponsor-scanner">
        <h3>Sponsor Scanner</h3>
        <p>Scan creator content for sponsor signals and brand opportunities.</p>
        <span class="status">YouTube API</span>
      </a>
      <a class="dashboard-card" href="/sponsor-tracking">
        <h3>Sponsor Tracking</h3>
        <p>Track, filter, and manage sponsor findings. Generate outreach emails.</p>
        <span class="status">{sponsor_status}</span>
      </a>
      <a class="dashboard-card" href="/contacts">
        <h3>Contacts Directory</h3>
        <p>Brand contact emails and information for outreach.</p>
        <span class="status">{sponsor_status}</span>
      </a>
    </div>
  </section>
</main>""",
    )


def _lead_queue_html(using_supabase: bool) -> str:
    status = "Supabase connected" if using_supabase else "Local memory mode"
    return _page(
        "Lead Queue | ISY",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow"><a href="/">Dashboard</a> / Lead Queue</p><h1>ISY Lead Queue</h1></div>
    <span class="status">{status}</span>
  </section>
  <section class="panel">
    <div class="actions top-actions">
      <a class="button secondary" href="/sponsor-scanner">Sponsor Scanner</a>
      <a class="button secondary" href="/sponsor-tracking">Sponsor Tracking</a>
    </div>
    <form method="post" action="/leads/intake">
      <label for="raw_text">Quick Slack-style intake</label>
      <textarea id="raw_text" name="raw_text" rows="5" placeholder="Hey ISY — check out Pivot Agency, pivotmediaagency.com. Shark brought this to me, they do influencer buying for DTC brands."></textarea>
      <div class="divider"><span>or add structured details</span></div>
      <div class="grid">
        <label>Company name<input name="name" placeholder="Pivot Agency" /></label>
        <label>Website URL<input name="website" placeholder="https://pivotmediaagency.com" /></label>
        <label>LinkedIn URL<input name="linkedin_url" placeholder="https://linkedin.com/company/..." /></label>
        <label>Source<input name="source" placeholder="Referral, trade show, Slack, email" /></label>
        <label>Source contact<input name="source_contact" placeholder="Shark" /></label>
        <label>Created by<input name="created_by" value="Web Form" /></label>
      </div>
      <label for="notes">Voice note transcript or notes</label>
      <textarea id="notes" name="notes" rows="4" placeholder="They do influencer buying for DTC brands and may have paid creator budgets."></textarea>
      <button type="submit">Create review prompt</button>
    </form>
  </section>
</main>""",
    )


def _review_html(lead) -> str:
    package_items = "".join(
        f"<li><strong>{_esc(item.get('package', ''))}</strong>: {_esc(item.get('reason', ''))}</li>"
        for item in lead.package_fit.get("recommendations", [])
    )
    signals = "".join(f"<li>{_esc(signal)}</li>" for signal in lead.enrichment_data.get("signals", [])) or "<li>No strong V1 signals found yet.</li>"
    return _page(
        f"{lead.name} | ISY Lead Queue",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow">Human review required</p><h1>{_esc(lead.name)}</h1></div>
    <span class="status">{_esc(lead.status.value)}</span>
  </section>
  <section class="panel">
    <div class="summary">
      <div><span>Type</span><strong>{_esc(lead.type.value)}</strong></div>
      <div><span>Priority</span><strong>{_esc(lead.priority.value)}</strong></div>
      <div><span>Coverage</span><strong>{_esc(', '.join(lead.coverage))}</strong></div>
      <div><span>Domain</span><strong>{_esc(lead.domain or 'n/a')}</strong></div>
    </div>
    <h2>Review Prompt</h2><pre class="prompt">{_esc(lead.review_prompt or '')}</pre>
    <h2>Package Fit</h2><ul>{package_items}</ul>
    <h2>Signals</h2><ul>{signals}</ul>
    <h2>Manual HubSpot Payload</h2><pre class="payload">{_esc(str(lead.hubspot_payload))}</pre>
    <div class="actions"><a class="button secondary" href="/lead-queue">Add another lead</a><a class="button secondary" href="/api/leads/{lead.id}">View JSON</a></div>
  </section>
</main>""",
    )


def _sponsor_scanner_html(youtube_enabled: bool) -> str:
    status = "YouTube API enabled" if youtube_enabled else "CSV demo mode"
    return _page(
        "Sponsor Signal Scanner",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow">DeFranco Media GTM</p><h1>Sponsor Signal Scanner</h1></div>
    <span class="status">{status}</span>
  </section>
  <section class="hero-panel compact">
    <div>
      <p class="eyebrow">YouTube-first sponsor discovery</p>
      <h2>Scan recent videos, captions, transcripts, descriptions, promo codes, and sponsor landing pages.</h2>
      <p>No outreach is sent. Findings are staged for human review and manual next steps.</p>
    </div>
  </section>
  <section class="panel">
    <form method="post" action="/sponsor-scanner/run" enctype="multipart/form-data">
      <label for="creator_csv">Creator/show CSV</label>
      <input id="creator_csv" name="creator_csv" type="file" accept=".csv" />
      <p class="helper">Leave blank to run the included 20-creator sample list.</p>
      <button type="submit">Scan sponsor signals</button>
    </form>
    <h2>V1 Guardrails</h2>
    <ul>
      <li>YouTube only.</li>
      <li>No LinkedIn scraping.</li>
      <li>No automatic HubSpot push or outreach.</li>
      <li>Human review required before any brand action.</li>
    </ul>
  </section>
</main>""",
    )


def _sponsor_results_html(findings, output_name: str) -> str:
    rows = "".join(
        f"""<tr>
  <td><strong>{_esc(finding.detected_brand)}</strong><br /><span>{_esc(finding.sponsor_category)}</span></td>
  <td>{_esc(finding.scanned_creator_show)}</td>
  <td>{finding.brand_priority_score}</td>
  <td>{_esc(finding.recommended_package_fit)}</td>
  <td>{_esc(finding.why_pursue_this_brand)}</td>
  <td>{_esc(finding.suggested_next_action)}</td>
</tr>"""
        for finding in findings[:25]
    )
    return _page(
        "Sponsor Signal Scanner Results",
        f"""
<main class="shell wide">
  <section class="topbar">
    <div><p class="eyebrow">Human review required</p><h1>Sponsor Findings</h1></div>
    <span class="status">{len(findings)} signals</span>
  </section>
  <section class="panel">
    <div class="actions top-actions">
      <a class="button secondary" href="/sponsor-scanner">Run another scan</a>
      <a class="button secondary" href="/sponsor-scanner/download/{_esc(output_name)}">Download CSV</a>
    </div>
    <div class="table-wrap"><table>
      <thead><tr><th>Brand</th><th>Creator/Show</th><th>Score</th><th>Package Fit</th><th>Why Pursue</th><th>Next Action</th></tr></thead>
      <tbody>{rows}</tbody>
    </table></div>
  </section>
</main>""",
    )


def _sponsor_tracking_html(findings: list, filter_criteria) -> str:
    rows = "".join(
        f"""<tr>
  <td><strong>{_esc(f.detected_brand)}</strong><br /><span class="muted">{_esc(f.sponsor_category or '')}</span></td>
  <td>{_esc(f.scanned_creator_show)}</td>
  <td>{f.brand_priority_score}</td>
  <td><span class="status-badge status-{f.status.value.lower().replace(' ', '-')}">{f.status.value}</span></td>
  <td><a href="/sponsor-tracking/{f.id}">View</a></td>
</tr>"""
        for f in findings
    )

    current_status = filter_criteria.status.value if filter_criteria.status else ""
    current_brand = filter_criteria.brand or ""
    current_creator = filter_criteria.creator or ""

    return _page(
        "Sponsor Tracking | ISY",
        f"""
<main class="shell wide">
  <section class="topbar">
    <div><p class="eyebrow"><a href="/">Dashboard</a> / Sponsor Tracking</p><h1>Sponsor Findings</h1></div>
    <span class="status">{len(findings)} findings</span>
  </section>
  <section class="panel">
    <div class="actions top-actions">
      <a class="button secondary" href="/sponsor-scanner">Run New Scan</a>
    </div>
    <form method="get" class="filter-form">
      <select name="status">
        <option value="">All Statuses</option>
        <option value="New" {"selected" if current_status == "New" else ""}>New</option>
        <option value="Reviewed" {"selected" if current_status == "Reviewed" else ""}>Reviewed</option>
        <option value="Contacted" {"selected" if current_status == "Contacted" else ""}>Contacted</option>
        <option value="Interested" {"selected" if current_status == "Interested" else ""}>Interested</option>
        <option value="Declined" {"selected" if current_status == "Declined" else ""}>Declined</option>
        <option value="Closed" {"selected" if current_status == "Closed" else ""}>Closed</option>
      </select>
      <input name="brand" placeholder="Filter by brand..." value="{_esc(current_brand)}" />
      <input name="creator" placeholder="Filter by creator..." value="{_esc(current_creator)}" />
      <button type="submit">Filter</button>
    </form>
    <div class="table-wrap"><table>
      <thead><tr><th>Brand</th><th>Creator</th><th>Score</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>{rows if rows else '<tr><td colspan="5" class="muted">No findings yet. Run a scan to get started.</td></tr>'}</tbody>
    </table></div>
  </section>
</main>""",
    )


def _sponsor_finding_detail_html(finding, emails: list) -> str:
    email_rows = "".join(
        f"""<tr>
  <td>{_esc(e.subject_line)}</td>
  <td>{e.status.value}</td>
  <td>{e.created_at.strftime('%Y-%m-%d') if e.created_at else 'N/A'}</td>
</tr>"""
        for e in emails
    )

    status_options = ""
    for s in ["New", "Reviewed", "Contacted", "Interested", "Declined", "Closed"]:
        selected = "selected" if finding.status.value == s else ""
        status_options += f'<option value="{s}" {selected}>{s}</option>'

    return _page(
        f"{finding.detected_brand} | Sponsor Tracking",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow"><a href="/">Dashboard</a> / <a href="/sponsor-tracking">Tracking</a></p><h1>{_esc(finding.detected_brand)}</h1></div>
    <span class="status-badge status-{finding.status.value.lower().replace(' ', '-')}">{finding.status.value}</span>
  </section>
  <section class="panel">
    <div class="summary">
      <div><span>Category</span><strong>{_esc(finding.sponsor_category or 'Unknown')}</strong></div>
      <div><span>Creator</span><strong>{_esc(finding.scanned_creator_show)}</strong></div>
      <div><span>Score</span><strong>{finding.brand_priority_score}</strong></div>
      <div><span>Package Fit</span><strong>{_esc(finding.recommended_package_fit or 'TBD')}</strong></div>
    </div>

    <h2>Why Pursue</h2>
    <p>{_esc(finding.why_pursue_this_brand or 'No rationale provided.')}</p>

    <h2>Source</h2>
    <p><strong>Video:</strong> {_esc(finding.source_video_title or 'N/A')}</p>
    <p><strong>URL:</strong> <a href="{_esc(finding.source_video_url or '#')}" target="_blank">{_esc(finding.source_video_url or 'N/A')}</a></p>
    <p><strong>Context:</strong> {_esc(finding.sponsor_context_snippet or 'N/A')}</p>

    <h2>Update Status</h2>
    <form method="post" action="/sponsor-tracking/{finding.id}/update">
      <div class="grid">
        <label>Status<select name="status">{status_options}</select></label>
        <label>Reviewed by<input name="reviewed_by" value="{_esc(finding.reviewed_by or '')}" /></label>
      </div>
      <label>Notes<textarea name="notes" rows="3">{_esc(finding.notes or '')}</textarea></label>
      <button type="submit">Update</button>
    </form>

    <h2>Generate Outreach Email</h2>
    <form method="post" action="/sponsor-tracking/{finding.id}/generate-email">
      <label>Template Type
        <select name="template_type">
          <option value="intro">Introduction</option>
          <option value="warm_intro">Warm Introduction</option>
          <option value="follow_up">Follow-up</option>
          <option value="generic">Generic</option>
        </select>
      </label>
      <button type="submit">Generate Email Draft</button>
    </form>

    {f'<h2>Outreach Emails ({len(emails)})</h2><div class="table-wrap"><table><thead><tr><th>Subject</th><th>Status</th><th>Created</th></tr></thead><tbody>{email_rows}</tbody></table></div>' if emails else ''}

    <h2>Actions</h2>
    <div class="actions">
      <a class="button" href="/contacts/add-for-finding/{finding.id}">Add Contact</a>
      <form method="post" action="/sponsor-tracking/{finding.id}/convert-to-lead" style="display:inline;">
        <button type="submit" class="button secondary">Convert to Lead</button>
      </form>
      <a class="button secondary" href="/sponsor-tracking">Back to List</a>
    </div>
  </section>
</main>""",
    )


def _email_draft_html(finding, email) -> str:
    return _page(
        f"Email Draft | {finding.detected_brand}",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow">Outreach Email Draft</p><h1>{_esc(finding.detected_brand)}</h1></div>
    <span class="status">Draft</span>
  </section>
  <section class="panel">
    <h2>Subject Line</h2>
    <pre class="prompt">{_esc(email.subject_line)}</pre>

    <h2>Email Body</h2>
    <pre class="prompt">{_esc(email.body_text)}</pre>

    <div class="actions">
      <a class="button secondary" href="/sponsor-tracking/{finding.id}">Back to Finding</a>
      <a class="button secondary" href="/api/outreach-emails/{email.id}">View JSON</a>
    </div>

    <p class="helper" style="margin-top: 24px;">
      <strong>Human-in-the-loop:</strong> This email is saved as a draft.
      Copy the content to your email client for manual sending after review.
    </p>
  </section>
</main>""",
    )


def _conversion_success_html(finding, lead) -> str:
    return _page(
        f"Converted | {finding.detected_brand}",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow">Conversion Successful</p><h1>{_esc(finding.detected_brand)} is now a Lead</h1></div>
    <span class="status">Success</span>
  </section>
  <section class="panel">
    <div class="summary">
      <div><span>Lead ID</span><strong>{lead.id}</strong></div>
      <div><span>Type</span><strong>{lead.type.value}</strong></div>
      <div><span>Priority</span><strong>{lead.priority.value}</strong></div>
      <div><span>Status</span><strong>{lead.status.value}</strong></div>
    </div>

    <h2>Review Prompt</h2>
    <pre class="prompt">{_esc(lead.review_prompt or '')}</pre>

    <div class="actions">
      <a class="button" href="/api/leads/{lead.id}">View Lead JSON</a>
      <a class="button secondary" href="/sponsor-tracking/{finding.id}">Back to Finding</a>
      <a class="button secondary" href="/sponsor-tracking">All Findings</a>
    </div>
  </section>
</main>""",
    )


def _contacts_directory_html(contacts: list, search_brand: str) -> str:
    rows = "".join(
        f"""<tr>
  <td><strong>{_esc(c.brand_name)}</strong></td>
  <td>{_esc(c.contact_name or '-')}</td>
  <td>{_esc(c.contact_title or '-')}</td>
  <td><a href="mailto:{_esc(c.email or '')}">{_esc(c.email or '-')}</a></td>
  <td>{_esc(c.phone or '-')}</td>
  <td><a href="/contacts/{c.id}">Edit</a></td>
</tr>"""
        for c in contacts
    )

    return _page(
        "Contacts Directory | ISY",
        f"""
<main class="shell wide">
  <section class="topbar">
    <div><p class="eyebrow"><a href="/">Dashboard</a> / Contacts</p><h1>Contacts Directory</h1></div>
    <span class="status">{len(contacts)} contacts</span>
  </section>
  <section class="panel">
    <form method="get" class="filter-form">
      <input name="brand" placeholder="Search by brand..." value="{_esc(search_brand)}" />
      <button type="submit">Search</button>
    </form>

    <div class="table-wrap"><table>
      <thead><tr><th>Brand</th><th>Contact Name</th><th>Title</th><th>Email</th><th>Phone</th><th>Actions</th></tr></thead>
      <tbody>{rows if rows else '<tr><td colspan="6" class="muted">No contacts yet. Add contacts from sponsor findings.</td></tr>'}</tbody>
    </table></div>

    <h2>Add New Contact</h2>
    <form method="post" action="/contacts/add">
      <div class="grid">
        <label>Brand Name *<input name="brand_name" required placeholder="Ground News" /></label>
        <label>Contact Name<input name="contact_name" placeholder="John Smith" /></label>
        <label>Title<input name="contact_title" placeholder="Partnerships Manager" /></label>
        <label>Email<input name="email" type="email" placeholder="john@groundnews.com" /></label>
        <label>Phone<input name="phone" placeholder="+1 555-123-4567" /></label>
        <label>LinkedIn URL<input name="linkedin_url" placeholder="https://linkedin.com/in/..." /></label>
        <label>Company Website<input name="company_website" placeholder="https://groundnews.com" /></label>
        <label>Source<input name="source" placeholder="Website, LinkedIn, Referral" /></label>
      </div>
      <label>Notes<textarea name="notes" rows="2" placeholder="How you found this contact..."></textarea></label>
      <input type="hidden" name="created_by" value="Web Form" />
      <button type="submit">Add Contact</button>
    </form>
  </section>
</main>""",
    )


def _contact_detail_html(contact) -> str:
    return _page(
        f"{contact.brand_name} Contact | ISY",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow"><a href="/">Dashboard</a> / <a href="/contacts">Contacts</a></p><h1>{_esc(contact.brand_name)}</h1></div>
  </section>
  <section class="panel">
    <div class="summary">
      <div><span>Contact</span><strong>{_esc(contact.contact_name or 'N/A')}</strong></div>
      <div><span>Title</span><strong>{_esc(contact.contact_title or 'N/A')}</strong></div>
      <div><span>Email</span><strong><a href="mailto:{_esc(contact.email or '')}">{_esc(contact.email or 'N/A')}</a></strong></div>
      <div><span>Phone</span><strong>{_esc(contact.phone or 'N/A')}</strong></div>
    </div>

    <h2>Additional Info</h2>
    <p><strong>LinkedIn:</strong> <a href="{_esc(contact.linkedin_url or '#')}" target="_blank">{_esc(contact.linkedin_url or 'N/A')}</a></p>
    <p><strong>Website:</strong> <a href="{_esc(contact.company_website or '#')}" target="_blank">{_esc(contact.company_website or 'N/A')}</a></p>
    <p><strong>Source:</strong> {_esc(contact.source or 'N/A')}</p>
    <p><strong>Notes:</strong> {_esc(contact.notes or 'None')}</p>

    <h2>Edit Contact</h2>
    <form method="post" action="/contacts/{contact.id}/update">
      <div class="grid">
        <label>Contact Name<input name="contact_name" value="{_esc(contact.contact_name or '')}" /></label>
        <label>Title<input name="contact_title" value="{_esc(contact.contact_title or '')}" /></label>
        <label>Email<input name="email" type="email" value="{_esc(contact.email or '')}" /></label>
        <label>Phone<input name="phone" value="{_esc(contact.phone or '')}" /></label>
        <label>LinkedIn URL<input name="linkedin_url" value="{_esc(contact.linkedin_url or '')}" /></label>
        <label>Company Website<input name="company_website" value="{_esc(contact.company_website or '')}" /></label>
      </div>
      <label>Notes<textarea name="notes" rows="2">{_esc(contact.notes or '')}</textarea></label>
      <button type="submit">Update Contact</button>
    </form>

    <div class="actions" style="margin-top: 24px;">
      <a class="button secondary" href="/contacts">Back to Directory</a>
    </div>
  </section>
</main>""",
    )


def _contact_added_html(contact) -> str:
    return _page(
        "Contact Added | ISY",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow">Success</p><h1>Contact Added</h1></div>
    <span class="status">Saved</span>
  </section>
  <section class="panel">
    <div class="summary">
      <div><span>Brand</span><strong>{_esc(contact.brand_name)}</strong></div>
      <div><span>Contact</span><strong>{_esc(contact.contact_name or 'N/A')}</strong></div>
      <div><span>Email</span><strong>{_esc(contact.email or 'N/A')}</strong></div>
      <div><span>Phone</span><strong>{_esc(contact.phone or 'N/A')}</strong></div>
    </div>

    <div class="actions" style="margin-top: 24px;">
      <a class="button" href="/contacts/{contact.id}">View Contact</a>
      <a class="button secondary" href="/contacts">All Contacts</a>
    </div>
  </section>
</main>""",
    )


def _add_contact_form_html(finding) -> str:
    return _page(
        f"Add Contact | {finding.detected_brand}",
        f"""
<main class="shell">
  <section class="topbar">
    <div><p class="eyebrow"><a href="/sponsor-tracking/{finding.id}">Back to Finding</a></p><h1>Add Contact for {_esc(finding.detected_brand)}</h1></div>
  </section>
  <section class="panel">
    <form method="post" action="/contacts/add">
      <input type="hidden" name="brand_name" value="{_esc(finding.detected_brand)}" />
      <input type="hidden" name="sponsor_finding_id" value="{finding.id}" />
      <input type="hidden" name="source" value="Sponsor Scanner - {_esc(finding.scanned_creator_show)}" />
      <input type="hidden" name="created_by" value="Web Form" />

      <div class="grid">
        <label>Contact Name<input name="contact_name" placeholder="John Smith" /></label>
        <label>Title<input name="contact_title" placeholder="Partnerships Manager" /></label>
        <label>Email<input name="email" type="email" placeholder="partnerships@{_esc(finding.detected_brand.lower().replace(' ', ''))}.com" /></label>
        <label>Phone<input name="phone" placeholder="+1 555-123-4567" /></label>
        <label>LinkedIn URL<input name="linkedin_url" placeholder="https://linkedin.com/in/..." /></label>
        <label>Company Website<input name="company_website" placeholder="https://..." /></label>
      </div>
      <label>Notes<textarea name="notes" rows="2" placeholder="Where you found this contact, role details, etc."></textarea></label>
      <button type="submit">Add Contact</button>
    </form>

    <div class="actions" style="margin-top: 24px;">
      <a class="button secondary" href="/sponsor-tracking/{finding.id}">Cancel</a>
    </div>
  </section>
</main>""",
    )


def _esc(value: object) -> str:
    import html

    return html.escape(str(value), quote=True)
