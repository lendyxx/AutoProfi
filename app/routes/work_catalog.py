from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for
)

from app import repository, security, validation

work_catalog_bp = Blueprint("work_catalog", __name__, url_prefix="/work-catalog")

CATEGORIES = [
    "Двигатель", "Тормозная система", "Ходовая часть", "Электрика",
    "Трансмиссия", "Кузовные работы", "Другое"
]


@work_catalog_bp.route("/")
@security.require_action("work_catalog.view")
def index():
    search = request.args.get("search", "").strip().lower()
    category = request.args.get("category", "")
    items = list(repository.docs("work_catalog"))
    if search:
        items = [
            item for item in items
            if search in str(item.get("name", "")).lower()
            or search in str(item.get("description", "")).lower()
        ]
    if category:
        items = [item for item in items if item.get("category") == category]
    return render_template(
        "work_catalog.html",
        works=items,
        categories=CATEGORIES,
        selected_category=category,
        search=search
    )


def _form_data():
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "")
    description = request.form.get("description", "").strip()
    if len(name) < 2 or not description or category not in CATEGORIES:
        raise ValueError("Заполните все обязательные поля и выберите категорию")
    try:
        duration = float(str(request.form.get("duration", "")).replace(",", "."))
    except ValueError:
        raise ValueError("Некорректное время выполнения")
    if duration <= 0 or duration > 200:
        raise ValueError("Время выполнения должно быть от 0.1 до 200 часов")
    return {
        "name": name,
        "category": category,
        "description": description,
        "price": str(validation.parse_money(request.form.get("price", ""))),
        "duration": duration
    }


@work_catalog_bp.route("/create", methods=["POST"])
@security.require_action("work_catalog.edit")
def create():
    try:
        data = _form_data()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("work_catalog.index"))
    data["created_at"] = repository.now_iso()
    repository.create_doc("work_catalog", data)
    flash("Услуга добавлена", "success")
    return redirect(url_for("work_catalog.index"))


@work_catalog_bp.route("/<work_id>/update", methods=["POST"])
@security.require_action("work_catalog.edit")
def update(work_id):
    if not repository.get_doc("work_catalog", work_id):
        abort(404)
    try:
        data = _form_data()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("work_catalog.index"))
    repository.update_doc("work_catalog", work_id, data)
    flash("Услуга обновлена", "success")
    return redirect(url_for("work_catalog.index"))


@work_catalog_bp.route("/<work_id>/delete", methods=["POST"])
@security.require_action("work_catalog.edit")
def delete(work_id):
    if not repository.get_doc("work_catalog", work_id):
        abort(404)
    repository.delete_doc("work_catalog", work_id)
    flash("Услуга удалена", "success")
    return redirect(url_for("work_catalog.index"))
