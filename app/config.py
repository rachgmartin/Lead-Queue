from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


load_dotenv(Path.cwd() / ".env")


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "local")
    app_base_url: str = os.getenv("APP_BASE_URL", "http://localhost:8000")
    supabase_url: str | None = os.getenv("SUPABASE_URL") or None
    supabase_service_role_key: str | None = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or None
    supabase_anon_key: str | None = os.getenv("SUPABASE_ANON_KEY") or None
    slack_signing_secret: str | None = os.getenv("SLACK_SIGNING_SECRET") or None
    http_timeout_seconds: float = float(os.getenv("HTTP_TIMEOUT_SECONDS", "8"))
    website_enrichment_enabled: bool = os.getenv("WEBSITE_ENRICHMENT_ENABLED", "false").lower() == "true"
    youtube_api_key: str | None = os.getenv("YOUTUBE_API_KEY") or None
    youtube_max_videos_per_channel: int = int(os.getenv("YOUTUBE_MAX_VIDEOS_PER_CHANNEL", "5"))
    sponsor_scanner_output_dir: str = os.getenv("SPONSOR_SCANNER_OUTPUT_DIR", "outputs")


settings = Settings()
