"""Сотрудники = реальные учётные записи Firebase из коллекции users."""

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for
)

from app import firebase, repository, security

employees_bp = Blueprint("employees", __name__, url_prefix="/employees")

ROLE_CODES = [role for role in security.ROLE_NAMES if role != "user"]


@employees_bp.route("/")
@security.require_action("employees.view")
def index():
    search = request.args.get("search", "").strip().lower()
    role = request.args.get("role", "")
    status = request.args.get("status", "")

    items = [
        item for item in repository.docs("users")
        if item.get("role") in security.STAFF_ROLES
    ]
    if search:
        items = [
            item for item in items
            if any(search in str(item.get(field, "")).lower()
                   for field in ("name", "email", "phone"))
        ]
    if role:
        items = [item for item in items if item.get("role") == role]
    if status:
        items = [item for item in items
                 if ("Активен" if item.get("active") else "Неактивен") == status]

    return render_template(
        "employees.html",
        employees=items,
        roles=ROLE_CODES,
        role_names=security.ROLE_NAMES,
        search=search,
        selected_role=role,
        selected_status=status,
        total_employees=len(items),
        active_employees=sum(1 for item in items if item.get("active"))
    )


def _last_active_admin(uid):
    admins = [
        item for item in repository.docs("users")
        if item.get("role") == "admin" and item.get("active") is True
    ]
    return len(admins) == 1 and admins[0]["id"] == uid


@employees_bp.route("/<uid>/role", methods=["POST"])
@security.require_action("employees.manage")
def change_role(uid):
    profile = repository.get_doc("users", uid)
    if not profile:
        abort(404)
    role = request.form.get("role", "")
    if role not in security.ROLE_NAMES:
        flash("Некорректная роль", "danger")
        return redirect(url_for("employees.index"))

    # Нельзя снять роль у последнего действующего администратора.
    if (profile.get("role") == "admin" and profile.get("active") is True
            and role != "admin" and _last_active_admin(uid)):
        flash("Нельзя изменить роль последнего активного администратора", "danger")
        return redirect(url_for("employees.index"))

    repository.update_doc("users", uid, {"role": role})
    flash("Роль сотрудника обновлена", "success")
    return redirect(url_for("employees.index"))


@employees_bp.route("/<uid>/status", methods=["POST"])
@security.require_action("employees.manage")
def change_status(uid):
    profile = repository.get_doc("users", uid)
    if not profile:
        abort(404)

    active = request.form.get("active") == "1"
    if not active and profile.get("role") == "admin" and _last_active_admin(uid):
        flash("Нельзя заблокировать последнего активного администратора", "danger")
        return redirect(url_for("employees.index"))
    if not active and uid == security.current_user()["uid"]:
        flash("Нельзя заблокировать собственную учётную запись", "danger")
        return redirect(url_for("employees.index"))

    # Синхронизация с Firebase Authentication:disabled запрещает вход на уровне Firebase.
    firebase.get_auth().update_user(uid, disabled=not active, app=firebase.get_app())
    repository.update_doc("users", uid, {"active": active})
    flash("Статус сотрудника обновлён", "success")
    return redirect(url_for("employees.index"))


@employees_bp.route("/<uid>/phone", methods=["POST"])
@security.require_action("employees.manage")
def update_phone(uid):
    if not repository.get_doc("users", uid):
        abort(404)
    phone = request.form.get("phone", "").strip()
    repository.update_doc("users", uid, {"phone": phone})
    flash("Телефон обновлён", "success")
    return redirect(url_for("employees.index"))
