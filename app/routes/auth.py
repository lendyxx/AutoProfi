from flask import (
    Blueprint,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
    current_app
)

from app import firebase, repository, security

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _bearer_token():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    return header.split(" ", 1)[1].strip()


@auth_bp.route("/login")
def login():
    if security.current_user():
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@auth_bp.route("/register", methods=["POST"])
def register():
    token = _bearer_token()
    if not token:
        return jsonify({"error": "Отсутствует токен авторизации"}), 401

    try:
        # Небольшой допуск: часы браузера и сервера могут расходиться на секунды.
        decoded = firebase.get_auth().verify_id_token(
            token, app=firebase.get_app(), clock_skew_seconds=60
        )
        uid = decoded["uid"]
        user_record = firebase.get_auth().get_user(uid, app=firebase.get_app())

        if repository.get_doc("users", uid):
            return jsonify({"error": "Пользователь уже зарегистрирован"}), 409

        # Роль назначается только здесь и только "user". Клиент не может её передать.
        repository.set_doc("users", uid, {
            "uid": uid,
            "name": (user_record.display_name or "Новый пользователь")[:100],
            "email": decoded.get("email", ""),
            "role": "user",
            "active": True,
            "phone": "",
            "created_at": repository.now_iso()
        })
        return jsonify({"success": True, "role": "user"}), 201

    except Exception:
        current_app.logger.exception("Ошибка регистрации пользователя")
        return jsonify({"error": "Не удалось зарегистрировать пользователя"}), 500


@auth_bp.route("/session", methods=["POST"])
def create_session():
    token = _bearer_token()
    if not token:
        return jsonify({"error": "Отсутствует токен авторизации"}), 401

    try:
        # Небольшой допуск: часы браузера и сервера могут расходиться на секунды.
        decoded = firebase.get_auth().verify_id_token(
            token, app=firebase.get_app(), clock_skew_seconds=60
        )
        uid = decoded["uid"]
        profile = repository.get_doc("users", uid)

        if not profile:
            return jsonify({"error": "Профиль пользователя не найден"}), 403
        if profile.get("active") is not True:
            return jsonify({"error": "Учётная запись заблокирована"}), 403
        if profile.get("role") not in security.ROLE_NAMES:
            return jsonify({"error": "Роль пользователя не настроена"}), 403

        # Блокировка в Firebase Authentication тоже запрещает вход.
        if firebase.get_auth().get_user(uid, app=firebase.get_app()).disabled:
            return jsonify({"error": "Учётная запись заблокирована"}), 403

        session.clear()
        session.permanent = True
        session["user_id"] = uid
        session["role"] = profile["role"]
        session["email"] = decoded.get("email", "")
        session["name"] = profile.get("name", "")

        return jsonify({"success": True, "role": profile["role"]})

    except Exception:
        current_app.logger.exception("Ошибка создания сессии")
        return jsonify({"error": "Не удалось проверить авторизацию"}), 401


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
