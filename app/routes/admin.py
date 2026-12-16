from __future__ import annotations

import csv
import io

from flask import Blueprint, jsonify, make_response, request
from flask_jwt_extended import jwt_required

from app.db import get_connection
from app.routes.common import current_user, forbidden, settings
from app.services.telemetry import track_event

admin_bp = Blueprint("admin", __name__)


def _csv_cell(value):
    if value is None:
        return ""
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def _admin_user():
    user = current_user()
    return user if user and user["is_active"] and user["role"] == "HR_ADMIN" else None


def _filters():
    parts: list[str] = []
    params: list[object] = []
    query = request.args.get("q", "").strip()[:160]
    skill = request.args.get("skill", "").strip()[:80]
    if query:
        parts.append("(cp.full_name ILIKE %s OR cp.email ILIKE %s OR r.original_filename ILIKE %s)")
        params.extend([f"%{query}%"] * 3)
    if skill:
        parts.append("%s = ANY(cp.technical_skills)")
        params.append(skill)
    return ("WHERE " + " AND ".join(parts)) if parts else "", params


@admin_bp.get("/overview")
@jwt_required()
def overview():
    user = _admin_user()
    if not user:
        return forbidden()
    with get_connection(settings()) as conn:
        totals = conn.execute(
            "SELECT count(*)::int AS total, count(*) FILTER (WHERE processing_status='PENDING')::int AS pending, "
            "count(*) FILTER (WHERE processing_status='PROCESSING')::int AS processing, "
            "count(*) FILTER (WHERE processing_status='FAILED')::int AS failed, "
            "round(avg(cp.overall_score),1) AS average_score FROM resumes r "
            "LEFT JOIN candidate_profiles cp ON cp.resume_id=r.id"
        ).fetchone()
        top_skills = conn.execute(
            "SELECT skill, count(*)::int AS count FROM candidate_profiles cp "
            "CROSS JOIN LATERAL unnest(cp.technical_skills) AS skill GROUP BY skill "
            "ORDER BY count DESC, skill LIMIT 12"
        ).fetchall()
    return jsonify({"kpis": totals, "top_skills": top_skills})


@admin_bp.get("/export-csv")
@jwt_required()
def export_csv():
    user = _admin_user()
    if not user:
        return forbidden()
    where, params = _filters()
    with get_connection(settings()) as conn:
        rows = conn.execute(
            "SELECT cp.full_name, cp.email, cp.phone, cp.technical_skills, cp.impact_score, cp.brevity_score, "
            "cp.style_score, cp.soft_skills_score, cp.overall_score, r.original_filename, r.processing_status, "
            "r.created_at, r.id::text AS resume_id FROM candidate_profiles cp "
            "JOIN resumes r ON r.id=cp.resume_id "
            f"{where} ORDER BY cp.overall_score DESC NULLS LAST, r.created_at DESC LIMIT 10000",
            params,
        ).fetchall()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["name", "email", "phone", "skills", "impact_score", "brevity_score", "style_score", "soft_skills_score", "overall_score", "resume_filename", "status", "uploaded_at", "resume_id"])
    for row in rows:
        writer.writerow([
            _csv_cell(row["full_name"]), _csv_cell(row["email"]), _csv_cell(row["phone"]),
            _csv_cell("; ".join(row["technical_skills"] or [])),
            row["impact_score"], row["brevity_score"], row["style_score"], row["soft_skills_score"],
            row["overall_score"], _csv_cell(row["original_filename"]), _csv_cell(row["processing_status"]),
            row["created_at"], row["resume_id"],
        ])
    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = 'attachment; filename="talentai-candidates.csv"'
    response.headers["Cache-Control"] = "private, no-store"
    track_event(user["id"], "admin_csv_exported", {"row_count": len(rows), "has_search_filter": bool(request.args.get("q")), "has_skill_filter": bool(request.args.get("skill"))})
    return response
