from __future__ import annotations

import logging
from typing import Any

from app.config import Settings

logger = logging.getLogger(__name__)
_client = None


def configure_posthog(settings: Settings) -> None:
    global _client
    if not settings.posthog_project_api_key:
        _client = None
        return
    from posthog import Posthog

    _client = Posthog(settings.posthog_project_api_key, host=settings.posthog_host)


def track_event(distinct_id: str, event_suffix: str, properties: dict[str, Any] | None = None) -> None:
    """Capture a namespaced TalentAI event; do not pass resume text or file bytes."""
    if _client is None:
        return
    event = event_suffix if event_suffix.startswith("talentai_") else f"talentai_{event_suffix}"
    safe_properties = {"app": "talentai", **(properties or {})}
    try:
        _client.capture(distinct_id=distinct_id, event=event, properties=safe_properties)
    except Exception:
        logger.exception("PostHog capture failed for event %s", event)
