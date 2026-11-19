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

        try:
            if not repository.get_doc("clients", client_id):
                raise ValueError("Выберите существующего клиента")
            vehicle = repository.get_doc("vehicles", vehicle_id)
            if not vehicle or vehicle.get("client_id") != client_id:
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
        flash("Запчасть списана со склада и добавлена в заявку", "success")
    except (ValueError, LookupError) as error:
        flash(str(error), "danger")
    return redirect(url_for("requests.detail", request_id=request_id))


@requests_bp.route("/<request_id>/delete", methods=["POST"])
@security.require_action("requests.delete")
def delete(request_id):
    if not repository.get_doc("requests", request_id):
        abort(404)
    repository.delete_doc("requests", request_id)
    flash("Заявка удалена", "success")
    return redirect(url_for("requests.index"))
