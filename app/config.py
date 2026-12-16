from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str | None
    database_name: str
    secret_key: str
    hr_access_code: str | None
    internal_webhook_secret: str | None
    event_dispatch_url: str | None
    max_resume_bytes: int
    phone_default_region: str
    sentry_dsn: str | None
    sentry_traces_sample_rate: float
    posthog_project_api_key: str | None
    posthog_host: str
    embedding_dimensions: int
    embedding_provider: str
    gemini_api_key: str | None
    hf_api_token: str | None
    allow_free_tier_data_sharing: bool
    allow_hf_paid_inference: bool

    @classmethod
    def from_env(cls) -> "Settings":
        dimensions = int(os.getenv("EMBEDDING_DIMENSIONS", "1536"))
        if dimensions != 1536:
            raise ValueError("EMBEDDING_DIMENSIONS must be 1536 to match the provisioned Neon schema")
        max_bytes = int(os.getenv("MAX_RESUME_BYTES", str(20 * 1024 * 1024)))
        if max_bytes <= 0 or max_bytes > 20 * 1024 * 1024:
            raise ValueError("MAX_RESUME_BYTES must be between 1 and 20 MiB")
        sample_rate = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1"))
        if not 0 <= sample_rate <= 1:
            raise ValueError("SENTRY_TRACES_SAMPLE_RATE must be between 0 and 1")
        provider = os.getenv("EMBEDDING_PROVIDER", "auto").strip().lower()
        if provider not in {"auto", "local-hash", "gemini", "huggingface"}:
            raise ValueError("EMBEDDING_PROVIDER must be auto, local-hash, gemini, or huggingface")
        return cls(
            database_url=os.getenv("DATABASE_URL") or None,
            database_name=os.getenv("DATABASE_NAME", "talentai"),
            secret_key=os.getenv("JWT_SECRET") or os.getenv("SECRET_KEY", "development-only-change-me"),
            hr_access_code=os.getenv("HR_ACCESS_CODE") or None,
            internal_webhook_secret=os.getenv("INTERNAL_WEBHOOK_SECRET") or None,
            event_dispatch_url=os.getenv("EVENT_DISPATCH_URL") or None,
            max_resume_bytes=max_bytes,
            phone_default_region=os.getenv("PHONE_DEFAULT_REGION", "IN"),
            sentry_dsn=os.getenv("SENTRY_DSN") or None,
            sentry_traces_sample_rate=sample_rate,
            posthog_project_api_key=os.getenv("POSTHOG_API_KEY") or os.getenv("POSTHOG_PROJECT_API_KEY") or None,
            posthog_host=os.getenv("POSTHOG_HOST", "https://eu.i.posthog.com"),
            embedding_dimensions=dimensions,
            embedding_provider=provider,
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            hf_api_token=os.getenv("HF_API_TOKEN") or None,
            allow_free_tier_data_sharing=_bool("ALLOW_FREE_TIER_DATA_SHARING"),
            allow_hf_paid_inference=_bool("ALLOW_HF_PAID_INFERENCE"),
        )
