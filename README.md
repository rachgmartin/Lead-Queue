# ISY Lead Queue MVP

Internal Slack-ready sales intelligence prototype for the ISY GTM team. The MVP captures brand, agency, PR, and referral leads, enriches them lightly, checks duplicates, suggests package fit and coverage, and keeps a human in the loop before any HubSpot action.

## Recommended MVP Architecture

FastAPI is the application layer. Supabase is the source of truth. Slack can hit the same intake pipeline through `/api/slack/command` once the Slack app is configured. V1 does not call paid enrichment APIs, scrape LinkedIn, push to HubSpot, or send outreach.

Flow:

1. User submits a Slack-style note or structured form.
2. `parser.py` extracts company, URL, source contact, and notes.
3. `duplicates.py` compares normalized company name, domain, and LinkedIn URL against Supabase rows.
4. `enrichment.py` extracts keyword signals from intake notes immediately. Live website fetching is available when `WEBSITE_ENRICHMENT_ENABLED=true`.
5. `classification.py`, `scoring.py`, `package_fit.py`, and `coverage.py` make transparent recommendations.
6. `review.py` returns a Slack-style human review prompt.
7. `repository.py` stores the draft lead in Supabase when configured, or local memory for demos.
8. `hubspot.py` prepares a manual payload only. It never sends automatically.

## Folder Structure

```text
app/
  main.py                  FastAPI routes, HTML form, Slack endpoints
  config.py                Environment configuration
  models.py                Pydantic models and enums
  services/
    parser.py              Slack/free-text intake parser
    normalization.py       URL, domain, and company-name normalization
    duplicates.py          Duplicate candidate detection
    enrichment.py          Simple website enrichment and signal extraction
    classification.py      Brand / Agency / PR / Other classification
    scoring.py             High / Medium / Low priority scoring
    package_fit.py         DeFranco Media package recommendations
    coverage.py            Coverage owner suggestions
    review.py              Human review prompt builder
    hubspot.py             Manual HubSpot payload preparation
    repository.py          Supabase/local-memory persistence
    pipeline.py            End-to-end intake workflow
  templates/
    index.html             Web intake form
    review.html            Human review page
  static/
    styles.css
sql/
  schema.sql               Supabase schema
  seed.sql                 Example test records
```

## Setup

1. Create and activate a Python 3.11 or 3.12 environment.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Copy `.env.example` to `.env` and fill in Supabase values if you want persistence.

```bash
cp .env.example .env
```

3. In Supabase SQL editor, run `sql/schema.sql`. Optionally run `sql/seed.sql`.

4. Start the app.

```bash
uvicorn app.main:app --reload
```

5. Open `http://localhost:8000`.

Example intake:

```text
Hey ISY — check out Pivot Agency, pivotmediaagency.com. Shark brought this to me, they do influencer buying for DTC brands.
```

## Environment Variables

Required for Supabase persistence:

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

Optional:

- `SUPABASE_ANON_KEY`
- `SLACK_SIGNING_SECRET`
- `APP_ENV`
- `APP_BASE_URL`
- `HTTP_TIMEOUT_SECONDS`
- `WEBSITE_ENRICHMENT_ENABLED`
- `HUBSPOT_PRIVATE_APP_TOKEN`
- `NOTION_API_KEY`
- `PROSPEO_API_KEY`
- `APOLLO_API_KEY`
- `HUNTER_API_KEY`
- `CLEARBIT_API_KEY`
- `FRONT_API_KEY`
- `READAI_API_KEY`
- `ADA_API_KEY`

## API Endpoints

- `GET /` web intake form
- `POST /leads/intake` form intake and review page
- `POST /api/leads/intake` JSON intake
- `GET /api/leads/{lead_id}` lead JSON
- `POST /api/leads/{lead_id}/confirm` human confirmation/update
- `GET /api/leads/{lead_id}/hubspot-payload` manual HubSpot payload
- `POST /api/slack/command` Slack slash-command compatible endpoint
- `POST /api/slack/events` Slack event endpoint placeholder and URL verification
- `GET /health` health check

JSON intake example:

```json
{
  "raw_text": "Hey ISY — check out Pivot Agency, pivotmediaagency.com. Shark brought this to me, they do influencer buying for DTC brands.",
  "created_by": "Rachel"
}
```

Confirmation example:

```json
{
  "status": "In Review",
  "coverage": ["Rachel", "Shelby"],
  "notes": "Human reviewed. Prioritize technical qualification, then relationship follow-up.",
  "reviewer": "Rachel"
}
```

## Supabase Schema

The table and enum definitions are in `sql/schema.sql`. The core table is `leads` with:

- `id uuid primary key`
- `name text`
- `type enum: Brand / Agency / PR / Other`
- `website text`
- `domain text`
- `linkedin_url text`
- `source text`
- `source_contact text`
- `priority enum: High / Medium / Low`
- `status enum: New / Enriched / In Review / Active / Dormant / Closed`
- `coverage text[]`
- `notes text`
- `enrichment_data jsonb`
- `contacts jsonb`
- `package_fit jsonb`
- `duplicate_of uuid nullable`
- `hubspot_id text nullable`
- `next_followup_at timestamptz`
- `created_by text`
- `created_at timestamptz`
- `updated_at timestamptz`

## Logic Summary

Duplicate detection:

- Normalize company names by lowercasing, removing punctuation, and dropping legal suffixes like `LLC`, `Inc`, `Agency`, and `Media`.
- Extract normalized website domain.
- Compare against existing Supabase rows by exact/similar company name, domain, and LinkedIn URL.
- Domain or LinkedIn match is high confidence. Similar name is medium confidence.

Classification:

- PR wins when PR and media-relations signals are present.
- Agency wins when agency, creator, influencer, media-buying, or performance marketing signals are present.
- Brand wins when DTC, store, product, consumer, subscription, apparel, or wellness signals are present.
- Otherwise `Other`.

Priority scoring:

- Agency leads score higher because one shop can unlock multiple brands.
- Creator, influencer, media buying, paid media, and campaign/budget signals increase priority.
- DTC, consumer, entertainment, tech, finance, wellness, lifestyle, news, and creator categories increase priority.
- Warm source contacts like Shark, Davin, Shelby, Rachel, Karlie, Dimas, or Ariel increase priority.
- Potential duplicates reduce priority until reviewed.

Package fit:

- Agency or creator-buying signals: Full DeFranco Media package.
- Broad consumer, tech, finance, news, or DTC: PDS main show.
- Culture, entertainment, creator, lifestyle, comedy: Crashing Out.
- Faith, values, wellness, family, community: In Good Faith.
- Short-form, clips, social, performance, creator: PDS Clips.
- Newsletter, email, daily, finance, consumer, DTC: Daily Dip newsletter.

Coverage:

- Agency/PR: Rachel for technical qualification, Shelby for relationship follow-up.
- Brand: Shelby first, Rachel for qualification.
- High priority: Davin added as final reviewer.
- Duplicate found: Dimas added for data/integration hygiene.

## Slack Design

Slash command:

- Command: `/isy-lead`
- Request URL: `https://your-domain.com/api/slack/command`
- Text: free-form intake note.
- Response: ephemeral Slack Block Kit review prompt with lead summary, priority, coverage, domain, and links.

Event endpoint:

- URL: `https://your-domain.com/api/slack/events`
- V1 supports Slack URL verification.
- Later: listen for app mentions or message shortcuts, then pass selected message text into the same intake pipeline.

Interactive buttons are intentionally not final in this MVP. The endpoint returns review links; once Slack app interactivity is enabled, add button actions for confirm, assign coverage, mark duplicate, and prepare HubSpot payload.

# Sponsor Signal Scanner MVP

Sponsor Signal Scanner is a YouTube-first workflow inside the same FastAPI app. It starts from a curated creator/show CSV, scans recent YouTube videos when `YOUTUBE_API_KEY` is configured, attempts transcript retrieval when `youtube-transcript-api` is installed, detects sponsor language, extracts likely brands/promos/URLs, ranks findings, and writes a human-review CSV. It does not send outreach, push to HubSpot, or scrape LinkedIn.

## Scanner Architecture

Flow:

1. `data/target_shows.csv` provides the curated target creator/show input. It is Google-Sheets-ready and can be imported into Sheets, edited, then exported back to CSV for the next scan.
2. `csv_io.py` parses the CSV into typed creator inputs.
3. `youtube.py` uses the YouTube Data API to resolve channels and fetch recent videos when `YOUTUBE_API_KEY` is present.
4. `transcripts.py` attempts transcript retrieval by video ID. Missing transcripts are allowed.
5. `detector.py` scans transcripts/descriptions for sponsor/ad-read language, likely brands, promo codes, and landing pages.
6. `scanner.py` falls back to `Known / Recent Sponsors` in CSV demo mode when no YouTube API key is present.
7. `scoring.py` computes brand priority, package fit, why-pursue notes, duplicate weighting, and next actions.
8. Results are shown at `/sponsor-scanner` and written as CSV under `outputs/`.

## Scanner Files

```text
app/services/sponsor_scanner/
  csv_io.py          Input/output CSV parsing
  youtube.py         YouTube Data API recent-video lookup
  transcripts.py     Optional transcript retrieval
  detector.py        Sponsor/ad-read detection and brand extraction
  scoring.py         Brand priority and package-fit scoring
  scanner.py         End-to-end scan orchestration
  models.py          Scanner dataclasses
app/templates/
  sponsor_scanner.html
  sponsor_scanner_results.html
data/
  target_shows.csv
  sponsor_scanner_creators.csv
  example_sponsor_signal_output.csv
scripts/
  run_sponsor_scanner.py
```

## Scanner Setup

Add these values to `.env`:

```bash
YOUTUBE_API_KEY=your_youtube_data_api_key
YOUTUBE_MAX_VIDEOS_PER_CHANNEL=2
YOUTUBE_TRANSCRIPT_VIDEOS_PER_CHANNEL=1
YOUTUBE_SCAN_WORKERS=6
SPONSOR_SCANNER_OUTPUT_DIR=outputs
```

For the lightweight local dashboard used during MVP testing:

```bash
python3 scripts/local_dashboard_server.py 8004
```

Then open `http://127.0.0.1:8004/`.

Run from the web app:

```bash
uvicorn app.main:app --reload
```

Then open `http://localhost:8000/sponsor-scanner`.

Run from the command line:

```bash
python scripts/run_sponsor_scanner.py \
  --input data/target_shows.csv \
  --output outputs/sponsor_signal_findings.csv
```

## Target Shows Sheet

The scanner now reads `data/target_shows.csv` by default. It contains the original curated show list plus:

- Prof G Markets
- Tom Bilyeu
- The Adam Friedland Show
- FLAGRANT

To use it as a Google Sheet:

1. Open Google Sheets.
2. Import `data/target_shows.csv`.
3. Add or edit shows in the sheet.
4. Export the sheet as CSV.
5. Replace `data/target_shows.csv` before the next scan.

The lightweight local dashboard also exposes a Target Shows page at `/target-shows`.

## Sponsor Detection Logic

The V1 detector looks for phrases like:

- `sponsored by`
- `today's sponsor`
- `thanks to`
- `brought to you by`
- `partnered with`
- `use code`
- `promo code`
- `go to`
- `visit`
- `link in the description`

It extracts:

- Brand names following sponsor phrases.
- Promo codes after `use code` or `promo code`.
- URLs/domains in the surrounding sponsor snippet.
- Sponsor category from keyword buckets such as Tech/SaaS, Consumer/DTC, Finance, Health/Wellness, Creator/Media, and Education.

## Brand Scoring Logic

`brand_priority_score` is capped at 20 and combines:

- Format similarity score.
- Audience similarity score.
- Sponsor relevance score.
- Target sponsor category bonus.
- Creator/show priority bonus.
- Duplicate/repeat sponsor bonus when the same brand appears across multiple scanned creators or videos.

High scores produce the next action: human review, CRM ownership check, and package pitch consideration. Medium scores go to watchlist validation. Low scores stay as weak signals.

## Scanner API

- `GET /sponsor-scanner` upload/run page.
- `POST /sponsor-scanner/run` form upload or default sample run.
- `POST /api/sponsor-scanner/run` API run.
- `GET /sponsor-scanner/download/{output_name}` output CSV download.

## Future Slack and Supabase Plan

Slack:

- Add `/sponsor-scan` slash command for running a saved creator list.
- Post top sponsor findings to a private review channel.
- Add interactive buttons for `Create Lead`, `Mark Duplicate`, `Assign Rachel`, `Assign Shelby`, and `Ignore`.

Supabase:

- Add `sponsor_signal_scans` and `sponsor_signal_findings` tables.
- Store scan provenance: creator CSV version, YouTube video ID, transcript availability, detection source, and reviewer status.
- Link confirmed sponsor findings to `leads` records.
- Keep Supabase as source of truth before any HubSpot push.

## Future Integration Plan

Slack:

- Add interactive button callbacks.
- Add app mention intake and message shortcut intake.
- Store Slack channel, message timestamp, and requester.

HubSpot:

- Keep manual review gate.
- Map Supabase lead fields to HubSpot company/contact properties.
- Add duplicate check against HubSpot company domain before push.
- Write `hubspot_id` only after reviewer-approved push.

Notion:

- Optional deal/research notes mirror for creative or sponsor review.
- Keep Supabase as source of truth.

Prospeo, Apollo, Hunter, Clearbit:

- Add provider modules under `app/services/integrations/`.
- Use them for company/contact enrichment only after consent and policy review.
- Store provenance in `enrichment_data`.
- Avoid personal contact enrichment unless there is a legitimate business purpose and the team has approved handling rules.

Read.ai / Ada:

- Intake voice-note or meeting transcript summaries.
- Extract company names, source contacts, budget/timing signals, and action items.
- Store transcript excerpts only when appropriate for internal use.

Front:

- Detect inbound sponsor or agency emails.
- Create queue items from approved inboxes.
- Link back to source conversation without auto-sending outreach.

## Limitations and Compliance Notes

- V1 enrichment is lightweight metadata and keyword extraction. Live website fetching is opt-in with `WEBSITE_ENRICHMENT_ENABLED=true` and is not a source of truth.
- LinkedIn URLs are stored if submitted, but V1 does not scrape LinkedIn.
- No automatic HubSpot push, outreach, email sending, or Slack DM automation.
- Website fetches should respect site terms, robots expectations, and rate limits before production use.
- Do not store unnecessary personal data. Keep source/contact notes business-relevant.
- Paid enrichment APIs should record provider, timestamp, fields returned, and confidence.
- Human review is required for duplicate resolution, owner assignment, package fit, and any external action.
