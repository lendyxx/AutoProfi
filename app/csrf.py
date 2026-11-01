"""Синхронизационный CSRF-токен, привязанный к Flask-сессии.
Стандартный механизм без дополнительных зависимостей (itsdangerous входит в Flask)."""

import hmac
import secrets

from flask import g, jsonify, request, session


def csrf_token():
    if hasattr(g, "csrf_token"):
        return g.csrf_token
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    g.csrf_token = token
    return token


def validate_token(token):
    expected = session.get("_csrf_token")
    return bool(
        expected and token
        and hmac.compare_digest(str(expected), str(token))
    )


def enforce_csrf():
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return None
    token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if validate_token(token):
        return None
    if request.is_json or "application/json" in request.headers.get("Accept", ""):
        return jsonify({"error": "Недействительный CSRF-токен"}), 400
    return "Недействительный CSRF-токен", 400
