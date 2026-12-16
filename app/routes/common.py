from __future__ import annotations

from flask import current_app, jsonify
from flask_jwt_extended import get_jwt_identity

from app.db import get_connection


def settings():
    return current_app.config["TALENTAI_SETTINGS"]


def current_user():
    identity = get_jwt_identity()
    if not identity:
        return None
    with get_connection(settings()) as conn:
        return conn.execute(
            "SELECT id::text AS id, email, role, is_active FROM users WHERE id = %s",
            (identity,),
        ).fetchone()


def forbidden():
    return jsonify({"error": "forbidden"}), 403


def not_found():
    return jsonify({"error": "not_found"}), 404
