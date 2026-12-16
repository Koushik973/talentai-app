from __future__ import annotations

import re
import secrets

import bcrypt
from flask import Blueprint, current_app, jsonify, make_response, request
from flask_jwt_extended import (create_access_token, jwt_required, set_access_cookies,
                                unset_jwt_cookies)

from app.db import get_connection
from app.routes.common import current_user, settings
from app.services.telemetry import track_event


auth_bp = Blueprint("auth", __name__)
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@auth_bp.get("/csrf")
def csrf_token():
    # JWT-Extended's double-submit CSRF cookie is returned for the JS header.
    return jsonify({"csrf_token": request.cookies.get("csrf_access_token")})


@auth_bp.post("/register")
def register():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "JSON object required"}), 400
    email = str(payload.get("email", "")).strip().lower()
    password = payload.get("password", "")
    if len(email) > 320 or not _EMAIL.fullmatch(email):
        return jsonify({"error": "Enter a valid email address"}), 400
    if not isinstance(password, str) or len(password) < 12 or len(password) > 72:
        return jsonify({"error": "Password must be between 12 and 72 UTF-8 bytes"}), 400
    if len(password.encode("utf-8")) > 72:
        return jsonify({"error": "Password must be at most 72 UTF-8 bytes"}), 400

    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")
    try:
        with get_connection(settings()) as conn:
            user = conn.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'USER') "
                "RETURNING id::text AS id, email, role",
                (email, password_hash),
            ).fetchone()
    except Exception as exc:
        # Do not echo SQL or database errors to the client.
        if getattr(exc, "sqlstate", None) == "23505":
            return jsonify({"error": "An account with that email already exists"}), 409
        current_app.logger.exception("Registration database operation failed")
        return jsonify({"error": "Unable to create account"}), 500

    response = make_response(jsonify({"user": user}), 201)
    set_access_cookies(response, create_access_token(identity=user["id"]))
    track_event(user["id"], "user_registered", {"role": "USER"})
    return response


@auth_bp.post("/hr-register")
def hr_register():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "JSON object required"}), 400
    email = str(payload.get("email", "")).strip().lower()
    password = payload.get("password", "")
    access_code = payload.get("access_code", "")
    if len(email) > 320 or not _EMAIL.fullmatch(email):
        return jsonify({"error": "Enter a valid email address"}), 400
    if not isinstance(password, str) or len(password) < 12 or len(password) > 72:
        return jsonify({"error": "Password must be between 12 and 72 UTF-8 bytes"}), 400
    if len(password.encode("utf-8")) > 72:
        return jsonify({"error": "Password must be at most 72 UTF-8 bytes"}), 400
    configured_code = settings().hr_access_code
    if not configured_code or not isinstance(access_code, str) or not secrets.compare_digest(access_code, configured_code):
        return jsonify({"error": "Invalid HR access code"}), 403

    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")
    try:
        with get_connection(settings()) as conn:
            user = conn.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'HR_ADMIN') "
                "RETURNING id::text AS id, email, role",
                (email, password_hash),
            ).fetchone()
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "23505":
            return jsonify({"error": "An account with that email already exists"}), 409
        current_app.logger.exception("HR registration database operation failed")
        return jsonify({"error": "Unable to create HR account"}), 500

    response = make_response(jsonify({"user": user}), 201)
    set_access_cookies(response, create_access_token(identity=user["id"]))
    track_event(user["id"], "user_registered", {"role": "HR_ADMIN"})
    return response


@auth_bp.post("/login")
def login():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"error": "JSON object required"}), 400
    email = str(payload.get("email", "")).strip().lower()
    password = payload.get("password", "")
    if not isinstance(password, str) or len(password.encode("utf-8")) > 72:
        return jsonify({"error": "Invalid email or password"}), 401
    with get_connection(settings()) as conn:
        user = conn.execute(
            "SELECT id::text AS id, email, role, password_hash, is_active FROM users WHERE email = %s",
            (email,),
        ).fetchone()
    valid = False
    if user and user["is_active"]:
        try:
            valid = bcrypt.checkpw(password.encode("utf-8"), user["password_hash"].encode("ascii"))
        except (ValueError, TypeError):
            valid = False
    if not valid:
        return jsonify({"error": "Invalid email or password"}), 401
    public_user = {key: user[key] for key in ("id", "email", "role")}
    response = make_response(jsonify({"user": public_user}))
    set_access_cookies(response, create_access_token(identity=user["id"]))
    track_event(user["id"], "user_logged_in", {"role": user["role"]})
    return response


@auth_bp.get("/me")
@jwt_required()
def me():
    user = current_user()
    if not user or not user["is_active"]:
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"user": {key: user[key] for key in ("id", "email", "role")}})


@auth_bp.post("/logout")
@jwt_required()
def logout():
    response = make_response(jsonify({"ok": True}))
    unset_jwt_cookies(response)
    return response
