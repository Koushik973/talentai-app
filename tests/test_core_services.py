from __future__ import annotations

from docx import Document

from app.services.chunking import chunk_resume
from app.services.embeddings import EmbeddingNotConfigured, NoEmbeddingProvider, to_pgvector
from app.services.nlp_extractor import extract_candidate_fields, extract_skills
from app.services.passwords import hash_password, verify_password
from app.services.rag_service import build_search_sql
from app.services.scoring_engine import score_resume
from app.services.text_extractor import ResumeExtractionError, extract_resume


def test_txt_extraction_and_candidate_fields():
    text = """Asha Reddy
asha.reddy@example.com
+91 98765 43210
Experience
Architected Python and PostgreSQL services; reduced costs by 25% for 10k+ users.
"""
    result = extract_resume(text.encode(), "resume.txt")
    fields = extract_candidate_fields(result.text)
    assert result.file_type == "txt"
    assert fields.name == "Asha Reddy"
    assert fields.email == "asha.reddy@example.com"
    assert fields.phone == "+919876543210"
    assert "Python" in fields.technical_skills
    assert "PostgreSQL" in fields.technical_skills


def test_skill_match_is_boundary_aware_and_curated():
    found = extract_skills("JavaScript and C++ are used; Java is separate. SQLAlchemy is not supported.")
    assert found == ("Java", "JavaScript", "C++")
    assert "SQL" not in found


def test_docx_extraction_includes_paragraphs_and_tables():
    document = Document()
    document.add_paragraph("Grace Hopper")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Skills"
    table.cell(0, 1).text = "Python"
    stream = __import__("io").BytesIO()
    document.save(stream)
    result = extract_resume(stream.getvalue(), "candidate.docx")
    assert "Grace Hopper" in result.text
    assert "Skills | Python" in result.text


def test_malformed_or_unsupported_uploads_fail_cleanly():
    try:
        extract_resume(b"x", "resume.exe")
        assert False, "expected unsupported extension error"
    except ResumeExtractionError as exc:
        assert "Only PDF" in str(exc)
    try:
        extract_resume(b"", "resume.txt")
        assert False, "expected empty file error"
    except ResumeExtractionError as exc:
        assert "empty" in str(exc)
    try:
        extract_resume(b"not a valid PDF", "resume.pdf")
        assert False, "expected malformed PDF error"
    except ResumeExtractionError as exc:
        assert "Could not parse PDF" in str(exc)
    try:
        extract_resume(b"resume text", "resume.txt", max_bytes=5)
        assert False, "expected upload size error"
    except ResumeExtractionError as exc:
        assert "upload limit" in str(exc)


def test_scoring_is_deterministic_and_weighted():
    text = """Contact
Email: t@example.com
Summary
Backend engineer.
Experience
- Architected a Python platform and scaled it to 10k+ users, reducing costs by 25%.
Projects
- Led and mentored a cross-functional team; presented results to stakeholders.
Education
BSc Computer Science
Skills
Python, PostgreSQL, Docker
"""
    first = score_resume(text)
    second = score_resume(text)
    assert first == second
    assert 0 <= first.overall <= 100
    assert first.impact > 50
    assert first.soft_skills > 50
    assert first.feedback
    assert abs(first.overall - (first.impact * .35 + first.brevity * .20 + first.style * .25 + first.soft_skills * .20)) < 0.02


def test_sparse_and_oversized_resume_brevity_penalties():
    sparse = score_resume("Python engineer")
    bloated = score_resume(("word " * 1300).strip())
    assert sparse.brevity < 70
    assert bloated.brevity < 70


def test_chunking_keeps_semantic_section_labels_and_overlap():
    words = " ".join(f"w{i}" for i in range(260))
    chunks = chunk_resume(f"Experience\n{words}\nProjects\nBuilt a search service.", max_words=100, overlap_words=20)
    assert len(chunks) >= 4
    assert chunks[0].section == "experience"
    assert chunks[-1].section == "projects"
    assert len(chunks[0].content.split()) == 100
    assert chunks[0].content.split()[-20:] == chunks[1].content.split()[:20]


def test_vector_dimensions_are_validated_and_no_paid_provider_is_selected():
    assert to_pgvector([0.0, 1.0], 2) == "[0,1]"
    provider = NoEmbeddingProvider(1536)
    try:
        provider.embed("query")
        assert False, "expected provider not configured"
    except EmbeddingNotConfigured:
        pass


def test_rag_sql_enforces_owner_scope_for_standard_users_only():
    user_sql, user_scoped = build_search_sql("USER")
    admin_sql, admin_scoped = build_search_sql("HR_ADMIN")
    assert user_scoped and "rc.owner_id = %s" in user_sql
    assert not admin_scoped and "rc.owner_id = %s" not in admin_sql


def test_password_hashing_uses_nonreversible_hashes():
    stored = hash_password("a-long-strong-passphrase")
    assert stored != "a-long-strong-passphrase"
    assert verify_password(stored, "a-long-strong-passphrase")
    assert not verify_password(stored, "incorrect-password")


def test_zero_key_embedding_fallback_is_deterministic_and_local(monkeypatch):
    from types import SimpleNamespace
    from app.services.embeddings import LocalHashEmbeddingProvider, get_embedding_provider

    settings = SimpleNamespace(embedding_provider="auto", embedding_dimensions=1536, gemini_api_key=None,
                               hf_api_token=None, allow_free_tier_data_sharing=False,
                               allow_hf_paid_inference=False)
    provider = get_embedding_provider(settings)
    assert isinstance(provider, LocalHashEmbeddingProvider)
    first = provider.embed("Python and PostgreSQL backend")
    second = provider.embed("Python and PostgreSQL backend")
    assert first == second
    assert len(first) == 1536
    assert abs(sum(value * value for value in first) - 1) < 1e-8
