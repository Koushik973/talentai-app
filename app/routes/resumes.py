from __future__ import annotations

import threading
from pathlib import PurePath
from urllib.parse import urlsplit

import requests
from flask import Blueprint, current_app, jsonify, make_response, request
from flask_jwt_extended import jwt_required
from werkzeug.utils import secure_filename

from app.db import get_connection
from app.routes.common import current_user, forbidden, settings
from app.services.resume_processor import process_resume_job
from app.services.telemetry import track_event

resumes_bp = Blueprint("resumes", __name__)
_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
}


def _valid_payload(filename: str, data: bytes) -> tuple[str | None, str | None]:
    extension = PurePath(filename).suffix.lower()
    content_type = _CONTENT_TYPES.get(extension)
    if not content_type:
        return None, "Only PDF, DOCX, and TXT files are supported"
    if not data:
        return None, "The uploaded file is empty"
    if extension == ".pdf" and not data.lstrip().startswith(b"%PDF-"):
        return None, "File does not have a valid PDF signature"
    if extension == ".docx" and not data.startswith(b"PK\x03\x04"):
        return None, "File does not have a valid DOCX container signature"
    if extension == ".txt":
        try:
            decoded = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                data.decode("utf-16")
            except UnicodeDecodeError:
                return None, "TXT files must be UTF-8 or UTF-16 encoded"
        else:
            if "\x00" in decoded:
                return None, "TXT files must contain text, not binary data"
    return content_type, None


def _dispatch(job_id: str) -> None:
    config = settings()
    if config.event_dispatch_url:
        if current_app.config.get("ENVIRONMENT") != "development" and urlsplit(config.event_dispatch_url).scheme != "https":
            current_app.logger.error("Production EVENT_DISPATCH_URL must use HTTPS")
            return
        if not config.internal_webhook_secret:
            current_app.logger.error("EVENT_DISPATCH_URL is set without INTERNAL_WEBHOOK_SECRET")
            return
        try:
            response = requests.post(
                config.event_dispatch_url,
                json={"job_id": job_id},
                headers={"X-Webhook-Secret": config.internal_webhook_secret},
                timeout=3,
            )
            response.raise_for_status()
            return
        except Exception:
            current_app.logger.exception("Could not dispatch resume job %s", job_id)
            return
    # Local development fallback only. Never rely on a background thread in Vercel/serverless.
    if current_app.config.get("ENVIRONMENT") == "development":
        app = current_app._get_current_object()
        threading.Thread(target=_process_in_app, args=(app, config, job_id), daemon=True).start()


def _process_in_app(app, config, job_id: str) -> None:
    with app.app_context():
        process_resume_job(config, job_id)


@resumes_bp.post("/upload")
@jwt_required()
def upload_resume():
    user = current_user()
    if not user or not user["is_active"]:
        return jsonify({"error": "unauthorized"}), 401
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"error": "Choose a resume file"}), 400
    original = secure_filename(upload.filename or "")
    if not original:
        return jsonify({"error": "A valid filename is required"}), 400
    data = upload.stream.read(settings().max_resume_bytes + 1)
    if len(data) > settings().max_resume_bytes:
        return jsonify({"error": "File exceeds the 20 MiB upload limit"}), 413
    content_type, error = _valid_payload(original, data)
    if error:
        return jsonify({"error": error}), 400

    with get_connection(settings()) as conn:
        resume = conn.execute(
            "INSERT INTO resumes (owner_id, original_filename, content_type, file_size_bytes, processing_status) "
            "VALUES (%s, %s, %s, %s, 'PENDING') RETURNING id::text AS id",
            (user["id"], original, content_type, len(data)),
        ).fetchone()
        conn.execute(
            "INSERT INTO resume_files (resume_id, file_data, content_type, file_size_bytes) VALUES (%s, %s, %s, %s)",
            (resume["id"], data, content_type, len(data)),
        )
        job = conn.execute(
            "INSERT INTO resume_jobs (resume_id, status) VALUES (%s, 'PENDING') RETURNING id::text AS id",
            (resume["id"],),
        ).fetchone()
    track_event(user["id"], "resume_uploaded", {"resume_id": resume["id"], "file_type": PurePath(original).suffix.lower(), "file_size_bytes": len(data)})
    _dispatch(job["id"])
    return jsonify({"resume_id": resume["id"], "job_id": job["id"], "status": "PENDING"}), 202


@resumes_bp.get("")
@jwt_required()
def list_resumes():
    user = current_user()
    if not user or not user["is_active"]:
        return jsonify({"error": "unauthorized"}), 401
    clauses = []
    params: list[object] = []
    if user["role"] != "HR_ADMIN":
        clauses.append("r.owner_id = %s")
        params.append(user["id"])
    search = request.args.get("q", "").strip()[:160]
    skill = request.args.get("skill", "").strip()[:80]
    if search:
        clauses.append("(r.original_filename ILIKE %s OR cp.full_name ILIKE %s OR cp.email ILIKE %s)")
        params.extend([f"%{search}%"] * 3)
    if skill:
        clauses.append("%s = ANY(cp.technical_skills)")
        params.append(skill)
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), 250)
    except ValueError:
        return jsonify({"error": "limit must be an integer between 1 and 250"}), 400
    params.append(limit)
    with get_connection(settings()) as conn:
        rows = conn.execute(
            f"SELECT r.id::text AS id, r.owner_id::text AS owner_id, r.original_filename, r.content_type, "
            "r.file_size_bytes, r.processing_status AS status, r.processing_error, r.created_at, "
            "cp.id::text AS candidate_id, cp.full_name, cp.email, cp.phone, cp.technical_skills, "
            "cp.impact_score, cp.brevity_score, cp.style_score, cp.soft_skills_score, cp.overall_score, "
            "cp.improvement_feedback FROM resumes r LEFT JOIN candidate_profiles cp ON cp.resume_id=r.id "
            f"{where} ORDER BY r.created_at DESC LIMIT %s",
            params,
        ).fetchall()
    return jsonify({"resumes": rows})


@resumes_bp.get("/<uuid:resume_id>/download")
@jwt_required()
def download_resume(resume_id):
    user = current_user()
    with get_connection(settings()) as conn:
        row = conn.execute(
            "SELECT r.owner_id::text AS owner_id, r.original_filename, f.content_type, f.file_data "
            "FROM resumes r JOIN resume_files f ON f.resume_id=r.id WHERE r.id=%s",
            (str(resume_id),),
        ).fetchone()
    if not row:
        return jsonify({"error": "not_found"}), 404
    if not user or not user["is_active"]:
        return jsonify({"error": "unauthorized"}), 401
    if user["role"] != "HR_ADMIN" and row["owner_id"] != user["id"]:
        return forbidden()
    response = make_response(bytes(row["file_data"]))
    response.headers["Content-Type"] = row["content_type"]
    filename = row["original_filename"].replace('"', "").replace("\\", "")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response
