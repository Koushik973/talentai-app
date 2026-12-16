from __future__ import annotations

import sentry_sdk
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required

from app.routes.common import current_user, settings
from app.services.embeddings import get_embedding_provider
from app.services.rag_service import semantic_search
from app.services.telemetry import track_event

rag_bp = Blueprint("rag", __name__)


@rag_bp.post("/search")
@jwt_required()
def search():
    user = current_user()
    if not user or not user["is_active"]:
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "JSON object required"}), 400
    query = payload.get("query", "")
    if not isinstance(query, str) or not query.strip() or len(query) > 1000:
        return jsonify({"error": "query must contain 1–1000 characters"}), 400
    try:
        limit = min(max(int(payload.get("limit", 10)), 1), 50)
    except (ValueError, TypeError):
        return jsonify({"error": "limit must be an integer between 1 and 50"}), 400
    try:
        provider = get_embedding_provider(settings())
        matches = semantic_search(settings(), query.strip(), user["id"], user["role"], provider, limit)
    except Exception:
        sentry_sdk.capture_exception()
        current_app.logger.exception("RAG search failed")
        return jsonify({"error": "search_unavailable"}), 503
    results = [
        {
            "candidate_id": match.candidate_id,
            "candidate_name": match.candidate_name,
            "overall_score": match.overall_score,
            "section": match.section,
            "snippet": match.snippet,
            "confidence": match.confidence,
            "citation": {"candidate_id": match.candidate_id, "resume_id": match.resume_id, "section": match.section},
        }
        for match in matches
    ]
    track_event(user["id"], "rag_searched", {"result_count": len(results), "role": user["role"], "embedding_provider": provider.provider_id})
    # Extractive response only: every clause is a citation to stored resume text.
    answer = f"Found {len(results)} matching resume passage(s). The cited excerpts below are the evidence for this search."
    return jsonify({"query": query.strip(), "answer": answer, "results": results})
