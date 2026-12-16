from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.db import get_connection
from app.services.embeddings import EmbeddingProvider, to_pgvector


@dataclass(frozen=True, slots=True)
class CandidateMatch:
    candidate_id: str
    candidate_name: str | None
    overall_score: float | None
    section: str
    snippet: str
    confidence: float
    resume_id: str | None = None


def build_search_sql(role: str, provider_id: str = "local", model_id: str = "hashed-tfidf-v1") -> tuple[str, bool]:
    """Return retrieval SQL and whether owner_id must be bound as a parameter."""
    if role not in {"USER", "CANDIDATE", "HR_ADMIN"}:
        raise ValueError("Unsupported role")
    owner_scoped = role != "HR_ADMIN"
    where_owner = " AND rc.owner_id = %s" if owner_scoped else ""
    sql = f"""
        SELECT rc.candidate_id::text AS candidate_id,
               cp.full_name AS candidate_name,
               cp.overall_score,
               cp.resume_id::text AS resume_id,
               rc.section,
               rc.content AS snippet,
               GREATEST(0.0, LEAST(1.0, 1 - (rc.embedding <=> %s::vector))) AS confidence
        FROM resume_chunks AS rc
        JOIN candidate_profiles AS cp ON cp.id = rc.candidate_id
        WHERE rc.embedding IS NOT NULL
          AND rc.embedding_provider = %s
          AND rc.embedding_model = %s{where_owner}
        ORDER BY rc.embedding <=> %s::vector
        LIMIT %s
    """
    return sql, owner_scoped


def semantic_search(
    settings: Settings,
    query: str,
    current_user_id: str,
    role: str,
    provider: EmbeddingProvider,
    limit: int = 10,
) -> list[CandidateMatch]:
    if role not in {"USER", "CANDIDATE", "HR_ADMIN"}:
        raise ValueError("Unsupported role")
    if not current_user_id:
        raise ValueError("Authenticated user id is required")
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    vector = to_pgvector(provider.embed(query, task_type="RETRIEVAL_QUERY"), provider.dimensions)
    sql, owner_scoped = build_search_sql(role, provider.provider_id, provider.model_id)
    params: list[Any] = [vector, provider.provider_id, provider.model_id]
    if owner_scoped:
        params.append(current_user_id)
    params.extend([vector, limit])
    with get_connection(settings) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        CandidateMatch(
            candidate_id=str(row["candidate_id"]),
            candidate_name=row["candidate_name"],
            overall_score=float(row["overall_score"]) if row["overall_score"] is not None else None,
            section=row["section"],
            snippet=row["snippet"],
            confidence=round(float(row["confidence"]), 4),
            resume_id=str(row["resume_id"]) if row["resume_id"] else None,
        )
        for row in rows
    ]
