from __future__ import annotations

import json
import logging

import sentry_sdk

from app.config import Settings
from app.db import get_connection
from app.services.chunking import chunk_resume
from app.services.embeddings import get_embedding_provider, to_pgvector
from app.services.nlp_extractor import extract_candidate_fields
from app.services.scoring_engine import score_resume
from app.services.text_extractor import extract_resume
from app.services.telemetry import track_event

logger = logging.getLogger(__name__)


def process_resume_job(settings: Settings, job_id: str) -> bool:
    """Claim one pending job, do CPU/API work outside the transaction, persist atomically."""
    with get_connection(settings) as conn:
        job = conn.execute(
            "UPDATE resume_jobs SET status='PROCESSING', attempt_count=attempt_count+1, "
            "started_at=now(), last_error=NULL WHERE id=%s AND status='PENDING' "
            "RETURNING id::text AS id, resume_id::text AS resume_id",
            (job_id,),
        ).fetchone()
        if not job:
            return False
        conn.execute("UPDATE resumes SET processing_status='PROCESSING', updated_at=now() WHERE id=%s", (job["resume_id"],))
        source = conn.execute(
            "SELECT r.owner_id::text AS owner_id, r.original_filename, r.file_size_bytes, "
            "f.file_data FROM resumes r JOIN resume_files f ON f.resume_id=r.id WHERE r.id=%s",
            (job["resume_id"],),
        ).fetchone()

    try:
        if not source:
            raise RuntimeError("Resume binary is missing")
        extracted = extract_resume(bytes(source["file_data"]), source["original_filename"], settings.max_resume_bytes)
        fields = extract_candidate_fields(extracted.text, settings.phone_default_region)
        score = score_resume(extracted.text)
        chunks = chunk_resume(extracted.text)
        provider = get_embedding_provider(settings)
        vectors = [(chunk, to_pgvector(provider.embed(chunk.content), provider.dimensions)) for chunk in chunks]

        with get_connection(settings) as conn:
            profile = conn.execute(
                "INSERT INTO candidate_profiles (owner_id, resume_id, full_name, email, phone, technical_skills, "
                "impact_score, brevity_score, style_score, soft_skills_score, overall_score, improvement_feedback) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb) "
                "ON CONFLICT (resume_id) DO UPDATE SET full_name=EXCLUDED.full_name, email=EXCLUDED.email, "
                "phone=EXCLUDED.phone, technical_skills=EXCLUDED.technical_skills, impact_score=EXCLUDED.impact_score, "
                "brevity_score=EXCLUDED.brevity_score, style_score=EXCLUDED.style_score, "
                "soft_skills_score=EXCLUDED.soft_skills_score, overall_score=EXCLUDED.overall_score, "
                "improvement_feedback=EXCLUDED.improvement_feedback, updated_at=now() "
                "RETURNING id::text AS id",
                (source["owner_id"], job["resume_id"], fields.name, fields.email, fields.phone,
                 list(fields.technical_skills), score.impact, score.brevity, score.style, score.soft_skills,
                 score.overall, json.dumps(list(score.feedback))),
            ).fetchone()
            conn.execute("DELETE FROM resume_chunks WHERE candidate_id=%s", (profile["id"],))
            for chunk, vector in vectors:
                conn.execute(
                    "INSERT INTO resume_chunks (candidate_id, owner_id, section, chunk_index, content, embedding, "
                    "embedding_provider, embedding_model) VALUES (%s, %s, %s, %s, %s, %s::vector, %s, %s)",
                    (profile["id"], source["owner_id"], chunk.section, chunk.chunk_index, chunk.content,
                     vector, provider.provider_id, provider.model_id),
                )
            conn.execute("UPDATE resumes SET raw_text=%s, processing_status='COMPLETED', processing_error=NULL, updated_at=now() WHERE id=%s", (extracted.text, job["resume_id"]))
            conn.execute("UPDATE resume_jobs SET status='COMPLETED', finished_at=now(), last_error=NULL WHERE id=%s", (job_id,))
        track_event(source["owner_id"], "resume_parsed_success", {"resume_id": job["resume_id"], "chunk_count": len(chunks), "embedding_provider": provider.provider_id})
        track_event(source["owner_id"], "candidate_scored", {"resume_id": job["resume_id"], "overall_score": score.overall})
        return True
    except Exception as exc:
        sentry_sdk.capture_exception(exc)
        logger.exception("Resume processing failed for job %s", job_id)
        safe_error = str(exc).replace("\n", " ")[:500]
        with get_connection(settings) as conn:
            conn.execute("UPDATE resume_jobs SET status='FAILED', last_error=%s, finished_at=now() WHERE id=%s", (safe_error, job_id))
            conn.execute("UPDATE resumes SET processing_status='FAILED', processing_error=%s, updated_at=now() WHERE id=%s", (safe_error, job["resume_id"]))
        track_event(source["owner_id"] if source else "system", "resume_processing_failed", {"resume_id": job["resume_id"]})
        return False
