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

vehicles_bp = Blueprint("vehicles", __name__, url_prefix="/vehicles")


@vehicles_bp.route("/")
@security.require_action("vehicles.view")
def index():
    search = request.args.get("search", "").strip().lower()
    clients = {item["id"]: item for item in repository.docs("clients")}
    items = []
    for vehicle in repository.docs("vehicles"):
        owner = clients.get(vehicle.get("client_id"), {})
        view = {
            **vehicle,
            "owner": owner.get("name", "Клиент не найден"),
            "display_id": str(vehicle["id"])[:8]
        }
        if not search or any(
            search in str(value).lower()
            for value in (view["brand"], view["model"], view["plate"], view["vin"], view["owner"])
        ):
            items.append(view)
    return render_template(
        "vehicles.html",
        vehicles=items,
        clients=list(clients.values()),
        search=search
    )


def build_vehicle_data(form, client_id=None, exclude_id=None):
    client_id = (client_id or form.get("client_id", "")).strip()
    if not repository.get_doc("clients", client_id):
        raise ValueError("Выберите существующего клиента")

    brand = form.get("brand", "").strip()
    model = form.get("model", "").strip()
    plate = form.get("plate", "").strip().upper()
    if len(brand) < 2 or len(model) < 1 or len(plate) < 5:
        raise ValueError("Заполните марку, модель и госномер")

    vin = validation.validate_vin(form.get("vin", ""))
    year = validation.validate_year(form.get("year", ""))

    for item in repository.docs("vehicles"):
        if item.get("plate", "").upper() == plate and item["id"] != exclude_id:
            raise ValueError("Автомобиль с таким госномером уже существует")
        if item.get("vin", "").upper() == vin and item["id"] != exclude_id:
            raise ValueError("Автомобиль с таким VIN уже существует")

    return {
        "client_id": client_id,
        "brand": brand,
        "model": model,
        "year": year,
        "plate": plate,
        "vin": vin
    }


def _form_data(exclude_id=None):
    return build_vehicle_data(request.form, exclude_id=exclude_id)


@vehicles_bp.route("/create", methods=["POST"])
@security.require_action("vehicles.edit")
def create():
    try:
        data = _form_data()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("vehicles.index"))

    data["created_at"] = repository.now_iso()
    repository.create_doc("vehicles", data)
    flash("Автомобиль добавлен", "success")
    return redirect(url_for("vehicles.index"))


@vehicles_bp.route("/<vehicle_id>/update", methods=["POST"])
@security.require_action("vehicles.edit")
def update(vehicle_id):
    if not repository.get_doc("vehicles", vehicle_id):
        abort(404)
    try:
        data = _form_data(exclude_id=vehicle_id)
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("vehicles.index"))

    repository.update_doc("vehicles", vehicle_id, data)
    flash("Данные автомобиля обновлены", "success")
    return redirect(url_for("vehicles.index"))


@vehicles_bp.route("/<vehicle_id>/delete", methods=["POST"])
@security.require_action("vehicles.edit")
def delete(vehicle_id):
    if not repository.get_doc("vehicles", vehicle_id):
        abort(404)
    repository.delete_doc("vehicles", vehicle_id)
    flash("Автомобиль удалён", "success")
    return redirect(url_for("vehicles.index"))
