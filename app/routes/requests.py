import secrets
from decimal import Decimal

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for
)

from app import presenters, repository, security, validation
from app.routes.vehicles import build_vehicle_data

requests_bp = Blueprint("requests", __name__, url_prefix="/requests")

STATUSES = [
    "Новая", "На диагностике", "Ожидает согласования", "Согласована",
    "В работе", "Готово", "Выдано", "Отменена"
]


@requests_bp.route("/")
@security.require_action("requests.view")
def index():
    search = request.args.get("search", "").strip().lower()
    status = request.args.get("status", "")
    items = [presenters.enrich_request(doc) for doc in repository.docs("requests")]

    if status:
        items = [item for item in items if item.get("status") == status]
    if search:
        items = [
            item for item in items
            if any(search in str(value).lower() for value in (
                item["id"], item["client"], item["car"], item["plate"], item["problem"]
            ))
        ]
    items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    page = presenters.paginate(items, per_page=10)
    page["rows"] = [presenters.enrich_request(item) for item in page["rows"]]
    return render_template(
        "requests.html",
        requests=page["rows"],
        paging=page,
        search=search,
        selected_status=status,
        statuses=STATUSES
    )


@requests_bp.route("/create", methods=["GET", "POST"])
@security.require_action("requests.create")
def create():
    clients = list(repository.docs("clients"))
    vehicles = list(presenters.catalogs()["vehicles"].values())
    mechanics = [
        item for item in repository.docs("users")
        if item.get("role") == "mechanic" and item.get("active") is True
    ]

    if request.method == "POST":
        client_id = request.form.get("client_id", "").strip()
        vehicle_id = request.form.get("vehicle_id", "").strip()
        assignee_id = request.form.get("assignee_id", "").strip()
        problem = request.form.get("problem", "").strip()
        new_client_name = request.form.get("new_client_name", "").strip()
        new_client_phone = request.form.get("new_client_phone", "").strip()
        new_client_email = request.form.get("new_client_email", "").strip()
        new_vehicle_brand = request.form.get("new_vehicle_brand", "").strip()
        new_vehicle_model = request.form.get("new_vehicle_model", "").strip()
        new_vehicle_year = request.form.get("new_vehicle_year", "").strip()
        new_vehicle_plate = request.form.get("new_vehicle_plate", "").strip()
        new_vehicle_vin = request.form.get("new_vehicle_vin", "").strip()

        try:
            # Быстрое добавление клиента и автомобиля прямо из формы заявки.
            if new_client_name or new_client_phone:
                if len(new_client_name) < 2 or not new_client_phone:
                    raise ValueError("Укажите имя и телефон нового клиента")
                client_id = repository.create_doc("clients", {
                    "name": new_client_name,
                    "phone": new_client_phone,
                    "email": new_client_email,
                    "cars": [],
                    "created_at": repository.now_iso()
                })
            if not repository.get_doc("clients", client_id):
                raise ValueError("Выберите существующего клиента")
            vehicle = repository.get_doc("vehicles", vehicle_id)
            if not vehicle and (new_vehicle_brand or new_vehicle_model or new_vehicle_plate):
                vehicle_data = build_vehicle_data({
                    "brand": new_vehicle_brand,
                    "model": new_vehicle_model,
                    "year": new_vehicle_year,
                    "plate": new_vehicle_plate,
                    "vin": new_vehicle_vin
                }, client_id=client_id)
                vehicle_data["created_at"] = repository.now_iso()
                vehicle_id = repository.create_doc("vehicles", vehicle_data)
                vehicle = repository.get_doc("vehicles", vehicle_id)
            if not vehicle or vehicle.get("client_id") != client_id:
                if new_client_name:
                    raise ValueError("Для нового клиента заполните данные автомобиля")
                raise ValueError("Автомобиль не найден у выбранного клиента")
            if len(problem) < 5:
                raise ValueError("Опишите проблему (минимум 5 символов)")
            if assignee_id and not any(item["id"] == assignee_id for item in mechanics):
                raise ValueError("Исполнитель должен быть активным механиком")
        except ValueError as error:
            flash(str(error), "danger")
        else:
            doc_id = repository.create_doc("requests", {
                "client_id": client_id,
                "vehicle_id": vehicle_id,
                "assignee_id": assignee_id,
                "problem": problem,
                "status": "Новая",
                "diagnosis": "",
                "works": [],
                "parts": [],
                "total_works": "0.00",
                "total_parts": "0.00",
                "subtotal": "0.00",
                "discount_percent": "0",
                "discount_reason": "",
                "discount_by": "",
                "discount_amount": "0.00",
                "total": "0.00",
                "history": [{
                    "event": "created",
                    "user_id": security.current_user()["uid"],
                    "created_at": repository.now_iso()
                }],
                "created_at": repository.now_iso()
            })
            flash("Заявка создана", "success")
            return redirect(url_for("requests.detail", request_id=doc_id))

    return render_template(
        "request_create.html",
        clients=clients,
        vehicles=vehicles,
        mechanics=mechanics,
        statuses=STATUSES
    )


@requests_bp.route("/<request_id>")
@security.require_action("requests.view")
def detail(request_id):
    item = repository.get_doc("requests", request_id)
    if not item:
        abort(404)
    view = presenters.enrich_request(item)
    user = security.current_user()
    allowed = [
        target for target, roles in security.TRANSITIONS.get(item.get("status"), {}).items()
        if user["role"] in roles
    ]
    return render_template(
        "request_detail.html",
        item=view,
        history=list(reversed(item.get("history", []))),
        allowed_transitions=allowed,
        mechanics=[
            doc for doc in repository.docs("users")
            if doc.get("role") == "mechanic" and doc.get("active") is True
        ],
        works=list(presenters.catalogs()["works"].values()),
        parts=list(presenters.catalogs()["parts"].values()),
        payments=[
            payment for payment in repository.docs("payments")
            if payment.get("request_id") == str(request_id)
        ],
        paid_total=repository.paid_total(request_id),
        statuses=STATUSES
    )


@requests_bp.route("/<request_id>/update", methods=["POST"])
@security.require_action("requests.view")
def update(request_id):
    item = repository.get_doc("requests", request_id)
    if not item:
        abort(404)
    user = security.current_user()
    updates = {}
    new_status = request.form.get("status", "").strip()

    if new_status and new_status != item.get("status"):
        if not security.transition_allowed(item.get("status"), new_status, user["role"]):
            flash("Недопустимый переход статуса или недостаточно прав", "danger")
            return redirect(url_for("requests.detail", request_id=request_id))
        try:
            repository.change_request_status(request_id, new_status, user["uid"])
        except (LookupError, ValueError) as error:
            flash(str(error), "danger")
            return redirect(url_for("requests.detail", request_id=request_id))

    assignee_id = request.form.get("assignee_id")
    if assignee_id is not None and assignee_id != (item.get("assignee_id") or ""):
        if not security.can(user, "requests.assign"):
            flash("Назначать исполнителя могут только приёмщик и администратор", "danger")
            return redirect(url_for("requests.detail", request_id=request_id))
        if assignee_id:
            assignee = repository.get_doc("users", assignee_id)
            if not assignee or assignee.get("role") != "mechanic" or not assignee.get("active"):
                flash("Исполнитель должен быть активным механиком", "danger")
                return redirect(url_for("requests.detail", request_id=request_id))
        updates["assignee_id"] = assignee_id

    diagnosis = request.form.get("diagnosis")
    if diagnosis is not None:
        updates["diagnosis"] = diagnosis.strip()[:2000]

    if updates:
        updates["updated_at"] = repository.now_iso()
        repository.update_doc("requests", request_id, updates)
    if updates or new_status:
        flash("Изменения сохранены", "success")
    return redirect(url_for("requests.detail", request_id=request_id))


@requests_bp.route("/<request_id>/work", methods=["POST"])
@security.require_action("requests.items")
def add_work(request_id):
    work_id = request.form.get("work_id", "").strip()
    work = repository.get_doc("work_catalog", work_id)
    if not work:
        flash("Работа не найдена", "danger")
        return redirect(url_for("requests.detail", request_id=request_id))
    try:
        quantity = validation.parse_int(request.form.get("quantity", "1"), 1)
        amount = (Decimal(str(work["price"])) * quantity).quantize(Decimal("0.01"))
        repository.add_request_item(request_id, "works", {
            "line_id": secrets.token_urlsafe(12),
            "work_id": work_id,
            "name": work.get("name", ""),
            "price": str(work["price"]),
            "quantity": quantity,
            "amount": str(amount)
        }, security.current_user()["uid"])
        flash("Работа добавлена в заявку", "success")
    except (ValueError, LookupError) as error:
        flash(str(error), "danger")
    return redirect(url_for("requests.detail", request_id=request_id))


@requests_bp.route("/<request_id>/part", methods=["POST"])
@security.require_action("requests.items")
def add_part(request_id):
    part_id = request.form.get("part_id", "").strip()
    try:
        part = repository.get_doc("parts", part_id)
        if not part:
            raise LookupError("Запчасть не найдена")
        quantity = validation.parse_int(request.form.get("quantity", "1"), 1)
        price = str(part["sale_price"])  # цена берётся из справочника, не из формы
        repository.add_request_item(request_id, "parts", {
            "line_id": secrets.token_urlsafe(12),
            "part_id": part_id,
            "name": part.get("name", ""),
            "price": price,
            "quantity": quantity,
            "amount": str(
                (Decimal(price) * quantity).quantize(Decimal("0.01"))
            )
        }, security.current_user()["uid"], part_id=part_id)
        flash("Запчасть добавлена в заказ-наряд", "success")
    except (ValueError, LookupError) as error:
        flash(str(error), "danger")
    return redirect(url_for("requests.detail", request_id=request_id))


@requests_bp.route("/<request_id>/item/<kind>/<line_id>/delete", methods=["POST"])
@security.require_action("requests.items")
def remove_item(request_id, kind, line_id):
    try:
        repository.remove_request_item(request_id, kind, line_id, security.current_user()["uid"])
        flash("Позиция удалена из заказ-наряда", "success")
    except (ValueError, LookupError) as error:
        flash(str(error), "danger")
    return redirect(url_for("requests.detail", request_id=request_id))


@requests_bp.route("/<request_id>/discount", methods=["POST"])
@security.require_action("requests.discount")
def discount(request_id):
    try:
        percent = Decimal(str(request.form.get("percent", "")).strip().replace(",", "."))
    except Exception:
        percent = Decimal("-1")
    reason = request.form.get("reason", "").strip()
    if not (Decimal("0") <= percent <= Decimal("100")):
        flash("Скидка должна быть от 0 до 100 %", "danger")
    elif len(reason) < 3:
        flash("Укажите основание скидки", "danger")
    else:
        try:
            repository.set_discount(request_id, percent, reason, security.current_user()["uid"])
            flash("Скидка применена", "success")
        except (ValueError, LookupError) as error:
            flash(str(error), "danger")
    return redirect(url_for("requests.detail", request_id=request_id))


PAYMENT_METHODS = ["Наличные", "Карта", "Безналичный расчёт"]


@requests_bp.route("/<request_id>/payment", methods=["POST"])
@security.require_action("requests.payment")
def payment(request_id):
    item = repository.get_doc("requests", request_id)
    if not item:
        abort(404)
    method = request.form.get("method", "")
    if method not in PAYMENT_METHODS:
        flash("Выберите способ оплаты", "danger")
        return redirect(url_for("requests.detail", request_id=request_id))
    try:
        amount = validation.parse_money(request.form.get("amount", ""))
        repository.add_payment(request_id, amount, method, security.current_user()["uid"])
        flash("Оплата зарегистрирована", "success")
    except ValueError as error:
        flash(str(error), "danger")
    return redirect(url_for("requests.detail", request_id=request_id))


@requests_bp.route("/<request_id>/print")
@security.require_action("requests.print")
def print_order(request_id):
    item = repository.get_doc("requests", request_id)
    if not item:
        abort(404)
    return render_template(
        "request_print.html",
        item=presenters.enrich_request(item),
        payment_methods=PAYMENT_METHODS
    )


@requests_bp.route("/<request_id>/delete", methods=["POST"])
@security.require_action("requests.delete")
def delete(request_id):
    if not repository.get_doc("requests", request_id):
        abort(404)
    repository.delete_doc("requests", request_id)
    flash("Заявка удалена", "success")
    return redirect(url_for("requests.index"))
