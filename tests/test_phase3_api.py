from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO

import pytest
from flask_jwt_extended import create_access_token

from app import create_app
from app.config import Settings
from app.services.rag_service import CandidateMatch


class FakeConnection:
    def __init__(self, one=None, many=None):
        self.one = one
        self.many = many or []
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        return self

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("FLASK_ENV", "development")
    base = Settings.from_env()
    settings = replace(base, database_url="postgresql://unused", secret_key="test-secret-key-that-is-long-enough",
                       internal_webhook_secret="test-webhook-secret", event_dispatch_url=None,
                       posthog_project_api_key=None, sentry_dsn=None)
    instance = create_app(settings)
    instance.config.update(TESTING=True, JWT_COOKIE_CSRF_PROTECT=False, ENVIRONMENT="production")
    return instance


def login_as(app, client, user_id="user-1"):
    with app.app_context():
        token = create_access_token(identity=user_id)
    client.set_cookie("access_token_cookie", token)


def context_for(connection):
    @contextmanager
    def factory(_settings):
        yield connection
    return factory


def test_user_cannot_download_another_users_resume(app, monkeypatch):
    from app.routes import resumes

    db = FakeConnection(one={"owner_id": "owner-2", "original_filename": "private.txt",
                             "content_type": "text/plain", "file_data": b"private"})
    monkeypatch.setattr(resumes, "get_connection", context_for(db))
    monkeypatch.setattr(resumes, "current_user", lambda: {"id": "owner-1", "role": "USER", "is_active": True})
    client = app.test_client()
    login_as(app, client)
    response = client.get("/api/resumes/11111111-1111-1111-1111-111111111111/download")
    assert response.status_code == 403
    assert response.get_json()["error"] == "forbidden"


def test_admin_csv_export_is_role_gated_and_contains_score_columns(app, monkeypatch):
    from app.routes import admin

    row = {"full_name": "Asha Reddy", "email": "asha@example.com", "phone": "+919876543210",
           "technical_skills": ["Python", "PostgreSQL"], "impact_score": 80, "brevity_score": 70,
           "style_score": 90, "soft_skills_score": 75, "overall_score": 79.25,
           "original_filename": "asha.txt", "processing_status": "COMPLETED", "created_at": "2026-01-01",
           "resume_id": "resume-1"}
    db = FakeConnection(many=[row])
    monkeypatch.setattr(admin, "get_connection", context_for(db))
    monkeypatch.setattr(admin, "current_user", lambda: {"id": "admin-1", "role": "HR_ADMIN", "is_active": True})
    client = app.test_client()
    login_as(app, client, "admin-1")
    response = client.get("/api/admin/export-csv?q=Asha&skill=Python")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert "overall_score" in response.get_data(as_text=True)
    assert "asha@example.com" in response.get_data(as_text=True)
    assert "talentai-candidates.csv" in response.headers["Content-Disposition"]


def test_rag_route_returns_cited_results_and_uses_authenticated_role(app, monkeypatch):
    from app.routes import rag

    observed = {}
    class Provider:
        provider_id = "local"
        model_id = "hashed-tfidf-v1"

    def search(_settings, query, user_id, role, _provider, limit):
        observed.update(query=query, user_id=user_id, role=role, limit=limit)
        return [CandidateMatch("candidate-1", "Asha Reddy", 81.0, "experience", "Scaled Postgres for 10k users.", 0.91)]

    monkeypatch.setattr(rag, "current_user", lambda: {"id": "user-7", "role": "USER", "is_active": True})
    monkeypatch.setattr(rag, "get_embedding_provider", lambda _settings: Provider())
    monkeypatch.setattr(rag, "semantic_search", search)
    client = app.test_client()
    login_as(app, client, "user-7")
    response = client.post("/api/rag/search", json={"query": "Postgres scale"})
    body = response.get_json()
    assert response.status_code == 200
    assert observed == {"query": "Postgres scale", "user_id": "user-7", "role": "USER", "limit": 10}
    assert body["results"][0]["snippet"] == "Scaled Postgres for 10k users."
    assert body["results"][0]["citation"]["section"] == "experience"


def test_upload_stores_bytea_and_creates_pending_durable_job(app, monkeypatch):
    from app.routes import resumes

    db = FakeConnection()
    # Return the IDs for the INSERT statements that request them.
    def execute(sql, params=None):
        db.calls.append((sql, params))
        if "INSERT INTO resumes" in sql:
            db.one = {"id": "resume-1"}
        elif "INSERT INTO resume_jobs" in sql:
            db.one = {"id": "job-1"}
        else:
            db.one = None
        return db
    db.execute = execute
    monkeypatch.setattr(resumes, "get_connection", context_for(db))
    monkeypatch.setattr(resumes, "current_user", lambda: {"id": "user-1", "role": "USER", "is_active": True})
    client = app.test_client()
    login_as(app, client)
    response = client.post("/api/resumes/upload", data={"file": (BytesIO(b"Asha Reddy\nPython engineer"), "asha.txt")}, content_type="multipart/form-data")
    assert response.status_code == 202
    assert response.get_json()["status"] == "PENDING"
    assert any("INSERT INTO resume_files" in sql for sql, _ in db.calls)
    assert any("INSERT INTO resume_jobs" in sql and "PENDING" in sql for sql, _ in db.calls)


def test_internal_processing_webhook_rejects_missing_secret(app):
    client = app.test_client()
    response = client.post("/api/events/process-resume", json={"job_id": "job-1"})
    assert response.status_code == 403
    assert response.get_json()["error"] == "forbidden"


def test_self_registration_cannot_assign_hr_admin(app, monkeypatch):
    from app.routes import auth

    db = FakeConnection()
    def execute(sql, params=None):
        db.calls.append((sql, params))
        db.one = {"id": "new-user", "email": params[0], "role": "USER"}
        return db
    db.execute = execute
    monkeypatch.setattr(auth, "get_connection", context_for(db))
    client = app.test_client()
    response = client.post("/api/auth/register", json={"email": "new@example.com", "password": "a-long-password-123"})
    assert response.status_code == 201
    assert response.get_json()["user"]["role"] == "USER"
    insert = next((sql, params) for sql, params in db.calls if "INSERT INTO users" in sql)
    assert "'USER'" in insert[0]
    assert insert[1][1] != "a-long-password-123"


def test_regular_user_is_forbidden_from_admin_export(app, monkeypatch):
    from app.routes import admin

    monkeypatch.setattr(admin, "current_user", lambda: {"id": "user-1", "role": "USER", "is_active": True})
    client = app.test_client()
    login_as(app, client, "user-1")
    response = client.get("/api/admin/export-csv")
    assert response.status_code == 403
    assert response.get_json()["error"] == "forbidden"


def test_csv_cells_neutralize_formula_prefixes():
    from app.routes.admin import _csv_cell

    assert _csv_cell("=HYPERLINK(\"https://attacker\")").startswith("'=")
    assert _csv_cell("Asha Reddy") == "Asha Reddy"
    assert _csv_cell(None) == ""


def test_resume_list_sql_is_owner_scoped_for_user(app, monkeypatch):
    from app.routes import resumes

    db = FakeConnection(many=[])
    monkeypatch.setattr(resumes, "get_connection", context_for(db))
    monkeypatch.setattr(resumes, "current_user", lambda: {"id": "owner-1", "role": "USER", "is_active": True})
    client = app.test_client()
    login_as(app, client, "owner-1")
    response = client.get("/api/resumes")
    assert response.status_code == 200
    query, params = db.calls[0]
    assert "r.owner_id = %s" in query
    assert params[0] == "owner-1"
