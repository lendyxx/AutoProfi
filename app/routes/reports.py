import csv
import io
from collections import Counter
from datetime import date as date_type
from decimal import Decimal

from flask import (
    Blueprint,
    make_response,
    render_template,
    request
)

from app import presenters, repository, security, validation

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")

CLOSED = ("Готово", "Выдано")
ACTIVE = ("Новая", "На диагностике", "Ожидает согласования", "Согласована", "В работе")


def _in_period(item, date_from, date_to, field="created_at"):
    value = str(item.get(field, ""))[:10]
    if date_from and value < date_from:
        return False
    if date_to and value > date_to:
        return False
    return True


def _period():
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()
    for name, value in (("date_from", date_from), ("date_to", date_to)):
        if value:
            try:
                date_type.fromisoformat(value)
            except ValueError:
                if name == "date_from":
                    date_from = ""
                else:
                    date_to = ""
    return date_from, date_to


@reports_bp.route("/")
@security.require_action("reports.view")
def index():
    date_from, date_to = _period()
    requests = [
        item for item in repository.docs("requests")
        if _in_period(item, date_from, date_to)
    ]
    parts = list(repository.docs("parts"))

    status_stats = Counter(item.get("status", "Неизвестно") for item in requests)
    revenue = sum(
        (Decimal(str(payment.get("amount", "0")))
         for payment in repository.docs("payments")
         if _in_period(payment, date_from, date_to, "paid_at")),
        Decimal("0")
    )
    total_stock_value = sum(
        (Decimal(str(part.get("purchase_price", "0"))) * int(part.get("quantity", 0))
         for part in parts),
        Decimal("0")
    )
    low_stock = [
        part for part in parts
        if int(part.get("quantity", 0)) <= int(part.get("min_quantity", 0))
    ]

    # Популярность = частота выполнения, а не самая высокая цена.
    frequency = Counter()
    for item in requests:
        for line in item.get("works", []):
            frequency[line.get("name", "")] += int(line.get("quantity", 1))
    work_catalog = {item["id"]: item for item in repository.docs("work_catalog")}
    popular_works = []
    for name, count in frequency.most_common(5):
        work = next((w for w in work_catalog.values() if w.get("name") == name), None)
        popular_works.append({
            "name": name,
            "category": work.get("category", "") if work else "—",
            "price": str(work["price"]) if work else "0.00",
            "duration": work.get("duration", 0) if work else 0,
            "count": count
        })

    return render_template(
        "reports.html",
        total_requests=len(requests),
        completed=sum(1 for item in requests if item.get("status") in CLOSED),
        active=sum(1 for item in requests if item.get("status") in ACTIVE),
        cancelled=sum(1 for item in requests if item.get("status") == "Отменена"),
        status_stats=dict(status_stats),
        low_stock=low_stock,
        total_stock_value=total_stock_value.quantize(Decimal("0.01")),
        popular_works=popular_works,
        revenue=revenue.quantize(Decimal("0.01")),
        date_from=date_from,
        date_to=date_to
    )


@reports_bp.route("/export")
@security.require_action("reports.view")
def export():
    date_from, date_to = _period()
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow([
        "Номер заявки", "Клиент", "Телефон", "Автомобиль", "Госномер",
        "Дата", "Статус", "Работы", "Запчасти", "Итого"
    ])

    requests = [
        item for item in repository.docs("requests")
        if _in_period(item, date_from, date_to)
    ]
    for item in requests:
        view = presenters.enrich_request(item)
        writer.writerow([
            validation.safe_csv(item["id"]),
            validation.safe_csv(view["client"]),
            validation.safe_csv(view["phone"]),
            validation.safe_csv(view["car"]),
            validation.safe_csv(view["plate"]),
            validation.safe_csv(view["date"]),
            validation.safe_csv(view["status"]),
            validation.safe_csv(", ".join(line.get("name", "") for line in item.get("works", []))),
            validation.safe_csv(", ".join(line.get("name", "") for line in item.get("parts", []))),
            validation.safe_csv(item.get("total", "0"))
        ])

    response = make_response("\ufeff" + output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = (
        "attachment; filename=autoprofi_requests.csv"
    )
    return response
