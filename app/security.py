"""Серверные роли и матрица прав. Доступ по умолчанию запрещён."""

from functools import wraps

from flask import abort, g, jsonify, redirect, request, session, url_for

from app import repository

ROLE_NAMES = {
    "admin": "Администратор",
    "receptionist": "Приёмщик",
    "mechanic": "Механик",
    "storekeeper": "Кладовщик",
    "director": "Директор",
    "user": "Пользователь",
}
STAFF_ROLES = set(ROLE_NAMES) - {"user"}

PERMISSIONS = {
    "dashboard.view": {"admin", "director", "receptionist", "mechanic", "storekeeper", "user"},
    "requests.view": {"admin", "director", "receptionist", "mechanic"},
    "requests.create": {"admin", "director", "receptionist"},
    "requests.assign": {"admin", "director", "receptionist"},
    "requests.items": {"admin", "director", "receptionist"},
    "requests.discount": {"admin", "director"},
    "requests.payment": {"admin", "director", "receptionist"},
    "requests.print": {"admin", "director", "receptionist", "mechanic"},
    "requests.delete": {"admin"},
    "clients.view": {"admin", "director", "receptionist"},
    "clients.edit": {"admin", "director", "receptionist"},
    "vehicles.view": {"admin", "director", "receptionist"},
    "vehicles.edit": {"admin", "director", "receptionist"},
    "work_catalog.view": {"admin", "director", "mechanic"},
    "work_catalog.edit": {"admin", "director"},
    "parts.view": {"admin", "director", "storekeeper"},
    "parts.edit": {"admin", "director", "storekeeper"},
    "parts.delete": {"admin"},
    "employees.view": {"admin", "director"},
    "employees.manage": {"admin"},
    "reports.view": {"admin", "director"},
}

# Допустимые переходы статусов и роли, которые их выполняют.
TRANSITIONS = {
    "Новая": {
        "На диагностике": {"admin", "director", "receptionist"},
        "Отменена": {"admin", "director", "receptionist"},
    },
    "На диагностике": {
        "Ожидает согласования": {"admin", "director", "mechanic"},
        "Отменена": {"admin", "director", "receptionist"},
    },
    "Ожидает согласования": {
        "Согласована": {"admin", "director", "receptionist"},
        "Отменена": {"admin", "director", "receptionist"},
    },
    "Согласована": {
        "В работе": {"admin", "director", "receptionist"},
        "Отменена": {"admin", "director", "receptionist"},
    },
    "В работе": {
        "Готово": {"admin", "director", "mechanic"},
        "Отменена": {"admin", "director", "receptionist"},
    },
    "Готово": {"Выдано": {"admin", "director", "receptionist"}},
    "Выдано": {},
    "Отменена": {},
}


def wants_json():
    return request.is_json or "application/json" in request.headers.get("Accept", "")


def unauthorized():
    if wants_json():
        return jsonify({"error": "Требуется авторизация"}), 401
    return redirect(url_for("auth.login"))


def forbidden():
    if wants_json():
        return jsonify({"error": "Недостаточно прав"}), 403
    abort(403)


def current_user():
    """Роль и статус берём из Firestore на каждый запрос, а не из сессии.
    Заблокированный пользователь теряет доступ сразу, без перелогина."""
    if hasattr(g, "current_user"):
        return g.current_user

    uid = session.get("user_id")
    user = None
    if uid:
        profile = repository.get_doc("users", uid)
        if profile and profile.get("active") is True:
            role = profile.get("role")
            if role in ROLE_NAMES:
                user = {
                    "uid": uid,
                    "role": role,
                    "name": profile.get("name", ""),
                    "email": profile.get("email", ""),
                }
    if user is None:
        session.clear()
    g.current_user = user
    return user


def can(user, action):
    return bool(user and user["role"] in PERMISSIONS.get(action, set()))


def transition_allowed(current, target, role):
    return target in TRANSITIONS.get(current, {}) and role in TRANSITIONS[current][target]


def require_action(action):
    """Декоратор для всех защищённых маршрутов."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                return unauthorized()
            if not can(user, action):
                return forbidden()
            return view(*args, **kwargs)
        wrapped._required_action = action
        return wrapped
    return decorator
