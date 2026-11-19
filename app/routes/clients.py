from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for
)

from app import presenters, repository, security

clients_bp = Blueprint("clients", __name__, url_prefix="/clients")


@clients_bp.route("/")
@security.require_action("clients.view")
def index():
    search = request.args.get("search", "").strip().lower()
    items = list(repository.docs("clients"))
    if search:
        items = [
            item for item in items
            if any(search in str(item.get(field, "")).lower()
                   for field in ("name", "phone", "email"))
        ]
    items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    page = presenters.paginate(items, per_page=10)
    return render_template("clients.html", clients=page["rows"], paging=page, search=search)


def _form_data():
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    email = request.form.get("email", "").strip()
    if len(name) < 2 or not phone:
        raise ValueError("Укажите имя (минимум 2 символа) и телефон")
    if email and ("@" not in email or "." not in email):
        raise ValueError("Некорректный email")
    return {"name": name, "phone": phone, "email": email}


@clients_bp.route("/create", methods=["POST"])
@security.require_action("clients.edit")
def create():
    try:
        data = _form_data()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("clients.index"))

    data["cars"] = []
    data["created_at"] = repository.now_iso()
    repository.create_doc("clients", data)
    flash("Клиент добавлен", "success")
    return redirect(url_for("clients.index"))


@clients_bp.route("/<client_id>/update", methods=["POST"])
@security.require_action("clients.edit")
def update(client_id):
    if not repository.get_doc("clients", client_id):
        abort(404)
    try:
        data = _form_data()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("clients.index"))

    repository.update_doc("clients", client_id, data)
    flash("Данные клиента обновлены", "success")
    return redirect(url_for("clients.index"))


@clients_bp.route("/<client_id>/delete", methods=["POST"])
@security.require_action("clients.edit")
def delete(client_id):
    if not repository.get_doc("clients", client_id):
        abort(404)
    # Заявки хранят client_id; удаление клиента не стирает историю заявок.
    repository.delete_doc("clients", client_id)
    flash("Клиент удалён", "success")
    return redirect(url_for("clients.index"))
