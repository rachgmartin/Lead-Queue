create extension if not exists pgcrypto;

do $$
begin
  create type lead_type as enum ('Brand', 'Agency', 'PR', 'Other');
exception
  when duplicate_object then null;
end $$;

do $$
begin
  create type lead_priority as enum ('High', 'Medium', 'Low');
exception
  when duplicate_object then null;
end $$;

do $$
begin
  create type lead_status as enum ('New', 'Enriched', 'In Review', 'Active', 'Dormant', 'Closed');
exception
  when duplicate_object then null;
end $$;

create table if not exists leads (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  type lead_type not null default 'Other',
  website text,
  domain text,
  linkedin_url text,
  source text,
  source_contact text,
  priority lead_priority not null default 'Medium',
  status lead_status not null default 'New',
  coverage text[] not null default '{}',
  notes text,
  enrichment_data jsonb not null default '{}'::jsonb,
  contacts jsonb not null default '[]'::jsonb,
  package_fit jsonb not null default '{}'::jsonb,
  duplicate_of uuid references leads(id),
  hubspot_id text,
  next_followup_at timestamptz,
  created_by text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists leads_name_idx on leads using btree (lower(name));
create index if not exists leads_domain_idx on leads using btree (domain);
create index if not exists leads_linkedin_url_idx on leads using btree (linkedin_url);
create index if not exists leads_status_idx on leads using btree (status);
create index if not exists leads_priority_idx on leads using btree (priority);
create index if not exists leads_enrichment_data_gin_idx on leads using gin (enrichment_data);

create or replace function set_updated_at()
returns trigger as $$
begin
  new.updated_at = now();
  return new;
end;
$$ language plpgsql;

drop trigger if exists leads_set_updated_at on leads;
create trigger leads_set_updated_at
before update on leads
for each row execute function set_updated_at();

alter table leads enable row level security;

drop policy if exists "service role can manage leads" on leads;
create policy "service role can manage leads"
on leads
for all
using (auth.role() = 'service_role')
with check (auth.role() = 'service_role');

-- Sponsor Finding Status Enum
do $$
begin
  create type sponsor_finding_status as enum (
    'New', 'Reviewed', 'Contacted', 'Interested', 'Declined', 'Closed'
  );
exception
  when duplicate_object then null;
end $$;

-- Outreach Email Status Enum
do $$
begin
  create type outreach_email_status as enum (
    'Draft', 'Ready', 'Sent', 'Replied', 'Bounced'
  );
exception
  when duplicate_object then null;
end $$;

-- Sponsor Findings Table
create table if not exists sponsor_findings (
  id uuid primary key default gen_random_uuid(),
  detected_brand text not null,
  sponsor_category text,
  scanned_creator_show text not null,
  brand_priority_score integer not null default 0,
  recommended_package_fit text,
  why_pursue_this_brand text,
  suggested_next_action text,
  source_video_title text,
  source_video_url text,
  published_date date,
  sponsor_context_snippet text,
  promo_code_or_url text,
  status sponsor_finding_status not null default 'New',
  notes text,
  reviewed_by text,
  reviewed_at timestamptz,
  converted_lead_id uuid references leads(id),
  scan_batch_id text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists sponsor_findings_brand_idx on sponsor_findings using btree (lower(detected_brand));
create index if not exists sponsor_findings_creator_idx on sponsor_findings using btree (lower(scanned_creator_show));
create index if not exists sponsor_findings_status_idx on sponsor_findings using btree (status);
create index if not exists sponsor_findings_score_idx on sponsor_findings using btree (brand_priority_score desc);

drop trigger if exists sponsor_findings_set_updated_at on sponsor_findings;
create trigger sponsor_findings_set_updated_at
before update on sponsor_findings
for each row execute function set_updated_at();

alter table sponsor_findings enable row level security;

drop policy if exists "service role can manage sponsor_findings" on sponsor_findings;
create policy "service role can manage sponsor_findings"
on sponsor_findings
for all
using (auth.role() = 'service_role')
with check (auth.role() = 'service_role');

-- Outreach Emails Table
create table if not exists outreach_emails (
  id uuid primary key default gen_random_uuid(),
  sponsor_finding_id uuid references sponsor_findings(id) on delete cascade,
  lead_id uuid references leads(id) on delete set null,
  recipient_name text,
  recipient_email text,
  recipient_company text,
  subject_line text not null,
  body_text text not null,
  template_context jsonb not null default '{}'::jsonb,
  status outreach_email_status not null default 'Draft',
  sent_at timestamptz,
  sent_by text,
  created_by text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists outreach_emails_finding_idx on outreach_emails using btree (sponsor_finding_id);
create index if not exists outreach_emails_lead_idx on outreach_emails using btree (lead_id);
create index if not exists outreach_emails_status_idx on outreach_emails using btree (status);

drop trigger if exists outreach_emails_set_updated_at on outreach_emails;
create trigger outreach_emails_set_updated_at
before update on outreach_emails
for each row execute function set_updated_at();

alter table outreach_emails enable row level security;

drop policy if exists "service role can manage outreach_emails" on outreach_emails;
create policy "service role can manage outreach_emails"
on outreach_emails
for all
using (auth.role() = 'service_role')
with check (auth.role() = 'service_role');

-- Brand Contacts Table
create table if not exists brand_contacts (
  id uuid primary key default gen_random_uuid(),
  brand_name text not null,
  contact_name text,
  contact_title text,
  email text,
  phone text,
  linkedin_url text,
  company_website text,
  source text,
  notes text,
  sponsor_finding_id uuid references sponsor_findings(id) on delete set null,
  lead_id uuid references leads(id) on delete set null,
  created_by text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists brand_contacts_brand_idx on brand_contacts using btree (lower(brand_name));
create index if not exists brand_contacts_email_idx on brand_contacts using btree (lower(email));
create index if not exists brand_contacts_finding_idx on brand_contacts using btree (sponsor_finding_id);

drop trigger if exists brand_contacts_set_updated_at on brand_contacts;
create trigger brand_contacts_set_updated_at
before update on brand_contacts
for each row execute function set_updated_at();

alter table brand_contacts enable row level security;

drop policy if exists "service role can manage brand_contacts" on brand_contacts;
create policy "service role can manage brand_contacts"
on brand_contacts
for all
using (auth.role() = 'service_role')
with check (auth.role() = 'service_role');
