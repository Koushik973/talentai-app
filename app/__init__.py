from __future__ import annotations

import os
from urllib.parse import parse_qs, urlencode
from datetime import timedelta

from flask import Flask, jsonify, render_template, request
from flask_jwt_extended import JWTManager
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import Settings
from app.db import get_connection
from app.services.telemetry import configure_posthog

jwt = JWTManager()


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or Settings.from_env()
    environment = os.getenv("FLASK_ENV", "production").lower()
    if environment != "development" and (
        settings.secret_key == "development-only-change-me" or len(settings.secret_key.encode("utf-8")) < 32
    ):
        raise RuntimeError("Set JWT_SECRET to a random value of at least 32 bytes before running outside development")

    app = Flask(__name__)
    app.config.update(
        TALENTAI_SETTINGS=settings,
        ENVIRONMENT=environment,
        MAX_CONTENT_LENGTH=settings.max_resume_bytes + 1024 * 1024,
        SECRET_KEY=settings.secret_key,
        JWT_SECRET_KEY=settings.secret_key,
        JWT_TOKEN_LOCATION=["cookies"],
        JWT_COOKIE_SECURE=environment != "development",
        JWT_COOKIE_SAMESITE="Lax",
        JWT_COOKIE_CSRF_PROTECT=True,
        JWT_ACCESS_CSRF_HEADER_NAME="X-CSRF-TOKEN",
        JWT_ACCESS_CSRF_COOKIE_NAME="csrf_access_token",
        JWT_ACCESS_TOKEN_EXPIRES=timedelta(hours=8),
        JSON_SORT_KEYS=False,
    )
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    wrapped_wsgi_app = app.wsgi_app

    def preserve_vercel_path(environ, start_response):
        """Restore the original path after Vercel's backend rewrite."""
        query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        original = query.pop("__talentai_path", [None])[0]
        if original:
            environ["PATH_INFO"] = original
            environ["REQUEST_URI"] = original
            environ["QUERY_STRING"] = urlencode(query, doseq=True)
        return wrapped_wsgi_app(environ, start_response)

    app.wsgi_app = preserve_vercel_path

    if settings.sentry_dsn:
        import sentry_sdk
        from sentry_sdk.integrations.flask import FlaskIntegration

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            integrations=[FlaskIntegration()],
            send_default_pii=False,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            environment=environment,
        )

    configure_posthog(settings)
    jwt.init_app(app)

    from app.routes.admin import admin_bp
    from app.routes.auth import auth_bp
    from app.routes.events import events_bp
    from app.routes.rag import rag_bp
    from app.routes.resumes import resumes_bp

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(resumes_bp, url_prefix="/api/resumes")
    app.register_blueprint(events_bp, url_prefix="/api/events")
    app.register_blueprint(rag_bp, url_prefix="/api/rag")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")

    @app.get("/")
    def dashboard():
        return render_template("dashboard.html")

    @app.get("/hr")
    def hr_portal():
        return render_template("hr_auth.html")

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok", "service": "talentai-api"})

    @app.get("/api/health")
    def api_health():
        """Production readiness probe including Neon and pgvector connectivity."""
        try:
            with get_connection(settings) as conn:
                row = conn.execute(
                    "SELECT current_database() AS database_name, "
                    "EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') AS pgvector_enabled"
                ).fetchone()
            if not row or not row["pgvector_enabled"]:
                return jsonify({
                    "status": "degraded",
                    "database": False,
                    "pgvector": False,
                    "app_env": os.getenv("APP_ENV", environment),
                }), 503
            return jsonify({
                "status": "ok",
                "database": True,
                "database_name": row["database_name"],
                "pgvector": True,
                "app_env": os.getenv("APP_ENV", environment),
            })
        except Exception:
            app.logger.exception("Production health check failed")
            return jsonify({
                "status": "degraded",
                "database": False,
                "pgvector": False,
                "app_env": os.getenv("APP_ENV", environment),
            }), 503

    @app.errorhandler(413)
    def request_too_large(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "File exceeds the 20 MiB upload limit"}), 413
        return "Request too large", 413

    @app.cli.command("bootstrap-admin")
    def bootstrap_admin():
        """Create the first HR_ADMIN from BOOTSTRAP_ADMIN_EMAIL/PASSWORD env vars."""
        import bcrypt
        from flask import current_app

        email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
        if not email or len(password) < 12:
            raise RuntimeError("Set BOOTSTRAP_ADMIN_EMAIL and a 12+ character BOOTSTRAP_ADMIN_PASSWORD")
        settings = current_app.config["TALENTAI_SETTINGS"]
        with get_connection(settings) as conn:
            existing = conn.execute("SELECT id, role FROM users WHERE email = %s", (email,)).fetchone()
            if existing:
                if existing["role"] != "HR_ADMIN":
                    raise RuntimeError("That email already belongs to a non-admin account; refusing role escalation")
                print("HR_ADMIN already exists; no changes made")
                return
            password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")
            conn.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'HR_ADMIN')",
                (email, password_hash),
            )
            print("HR_ADMIN account created")

    return app
