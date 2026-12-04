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

parts_bp = Blueprint("parts", __name__, url_prefix="/parts")

CATEGORIES = [
    "Фильтры", "Тормозная система", "Двигатель", "Подвеска",
    "Электрика", "Трансмиссия", "Расходные материалы", "Другое"
]


@parts_bp.route("/")
@security.require_action("parts.view")
def index():
    search = request.args.get("search", "").strip().lower()
    category = request.args.get("category", "")
    stock_filter = request.args.get("stock", "")
    items = list(repository.docs("parts"))

    if search:
        items = [
            item for item in items
            if search in str(item.get("name", "")).lower()
            or search in str(item.get("article", "")).lower()
        ]
    if category:
        items = [item for item in items if item.get("category") == category]
    if stock_filter == "low":
        items = [item for item in items
                 if int(item.get("quantity", 0)) <= int(item.get("min_quantity", 0))]
    elif stock_filter == "available":
        items = [item for item in items
                 if int(item.get("quantity", 0)) > int(item.get("min_quantity", 0))]

    return render_template(
        "parts.html",
        parts=items,
        categories=CATEGORIES,
        selected_category=category,
        stock_filter=stock_filter,
        search=search,
        movements=repository.list_stock_movements(10),
        total_parts=len(items),
        low_stock=sum(
            1 for item in items
            if int(item.get("quantity", 0)) <= int(item.get("min_quantity", 0))
        ),
        total_quantity=sum(int(item.get("quantity", 0)) for item in items)
    )


def _form_data():
    name = request.form.get("name", "").strip()
    article = request.form.get("article", "").strip().upper()
    category = request.form.get("category", "")
    if len(name) < 2 or not article or category not in CATEGORIES:
        raise ValueError("Заполните обязательные поля и выберите категорию")

    purchase = validation.parse_money(request.form.get("purchase_price", ""))
    sale = validation.parse_money(request.form.get("sale_price", ""))
    if purchase > sale and not request.form.get("price_override"):
        raise ValueError(
            "Закупочная цена больше продажной. Подтвердите операцию флажком "
            "«Принять убыток» или исправьте цены."
        )
    return {
        "name": name,
        "article": article,
        "category": category,
        "quantity": validation.parse_int(request.form.get("quantity", "")),
        "reserved": 0,
        "min_quantity": validation.parse_int(request.form.get("min_quantity", "")),
        "purchase_price": str(purchase),
        "sale_price": str(sale)
    }


@parts_bp.route("/create", methods=["POST"])
@security.require_action("parts.edit")
def create():
    try:
        data = _form_data()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("parts.index"))

    if any(item.get("article") == data["article"] for item in repository.docs("parts")):
        flash("Запчасть с таким артикулом уже существует", "danger")
        return redirect(url_for("parts.index"))

    data["created_at"] = repository.now_iso()
    repository.create_part_with_movement(data, security.current_user()["uid"])
    flash("Запчасть добавлена", "success")
    return redirect(url_for("parts.index"))


@parts_bp.route("/<part_id>/update", methods=["POST"])
@security.require_action("parts.edit")
def update(part_id):
    part = repository.get_doc("parts", part_id)
    if not part:
        abort(404)
    try:
        data = _form_data()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("parts.index"))
    if any(item.get("article") == data["article"] and item["id"] != part_id
           for item in repository.docs("parts")):
        flash("Запчасть с таким артикулом уже существует", "danger")
        return redirect(url_for("parts.index"))
    # Остаток и резерв меняются только через складские движения.
    data.pop("quantity", None)
    data.pop("reserved", None)
    repository.update_doc("parts", part_id, data)
    flash("Данные запчасти обновлены", "success")
    return redirect(url_for("parts.index"))


@parts_bp.route("/<part_id>/movement", methods=["POST"])
@security.require_action("parts.edit")
def movement(part_id):
    if not repository.get_doc("parts", part_id):
        abort(404)
    try:
        repository.apply_stock_movement(
            part_id,
            request.form.get("type", ""),
            request.form.get("quantity", ""),
            request.form.get("comment", "").strip(),
            security.current_user()["uid"]
        )
    except (ValueError, LookupError) as error:
        flash(str(error), "danger")
    else:
        flash("Складская операция выполнена", "success")
    return redirect(url_for("parts.index"))


@parts_bp.route("/<part_id>/delete", methods=["POST"])
@security.require_action("parts.delete")
def delete(part_id):
    if not repository.get_doc("parts", part_id):
        abort(404)
    for item in repository.docs("requests"):
        if item.get("status") in ("Выдано", "Отменена"):
            continue
        if any(line.get("part_id") == part_id for line in item.get("parts", [])):
            flash("Запчасть используется в активной заявке", "danger")
            return redirect(url_for("parts.index"))
    repository.delete_doc("parts", part_id)
    flash("Запчасть удалена", "success")
    return redirect(url_for("parts.index"))
