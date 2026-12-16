from __future__ import annotations

import hmac
from uuid import UUID

from flask import Blueprint, current_app, jsonify, request

from app.services.resume_processor import process_resume_job


events_bp = Blueprint("events", __name__)


@events_bp.post("/process-resume")
def process_resume_event():
    expected = current_app.config["TALENTAI_SETTINGS"].internal_webhook_secret
    supplied = request.headers.get("X-Internal-Webhook-Secret", "")
    if not expected or not supplied or not hmac.compare_digest(expected, supplied):
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "JSON object required"}), 400
    job_id = payload.get("job_id")
    if not isinstance(job_id, str):
        return jsonify({"error": "job_id is required"}), 400
    try:
        job_id = str(UUID(job_id))
    except ValueError:
        return jsonify({"error": "job_id must be a UUID"}), 400
    try:
        # Duplicate delivery is safe: only PENDING jobs can be claimed.
        processed = process_resume_job(current_app.config["TALENTAI_SETTINGS"], job_id)
    except Exception:
        current_app.logger.exception("Resume event processing failed")
        return jsonify({"error": "processing_error"}), 500
    return jsonify({"accepted": True, "processed": processed}), 202
