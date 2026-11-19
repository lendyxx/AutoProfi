"""Подготовка Firestore-документов для шаблонов."""

from datetime import datetime
from decimal import Decimal

from flask import g, request

from app import repository
from app.security import ROLE_NAMES


def money(value):
    number = Decimal(str(value or "0")).quantize(Decimal("0.01"))
    return f"{number:,.2f}".replace(",", " ") + " ₽"


def date(value):
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")
    text = str(value)
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%d.%m.%Y")
    except ValueError:
        return text[:10]


CATALOG_COLLECTIONS = {
    "clients": "clients",
    "vehicles": "vehicles",
    "users": "users",
    "parts": "parts",
    "works": "work_catalog",
}


def catalog(name):
    """Ленивая загрузка справочника: читается только запрошенная коллекция, один раз на запрос."""
    if not hasattr(g, "catalog_cache"):
        g.catalog_cache = {}
    if name not in g.catalog_cache:
        g.catalog_cache[name] = {
            item["id"]: item
            for item in repository.docs(CATALOG_COLLECTIONS[name])
        }
    return g.catalog_cache[name]


def catalogs():
    """Обратная совместимость: все справочники по требованию."""
    return {name: catalog(name) for name in CATALOG_COLLECTIONS}


def enrich_request(item):
    client = catalog("clients").get(item.get("client_id"), {})
    vehicle = catalog("vehicles").get(item.get("vehicle_id"), {})
    assignee = catalog("users").get(item.get("assignee_id"), {})
    return {
        **item,
        "client": client.get("name", "Клиент не найден"),
        "phone": client.get("phone", ""),
        "car": f"{vehicle.get('brand', '')} {vehicle.get('model', '')}".strip() or "Авто не найдено",
        "plate": vehicle.get("plate", ""),
        "assignee": assignee.get("name", ""),
        "display_id": str(item.get("id", ""))[:8],
        "total": str(item.get("total", "0")),
        "date": date(item.get("created_at")),
    }


def role_name(role):
    return ROLE_NAMES.get(role, "Пользователь")


def paginate(items, per_page=10):
    """Пагинация списка с сохранением параметров фильтра в ссылках."""
    try:
        page = max(1, int(request.args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    total = len(items)
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    start = (page - 1) * per_page
    args = request.args.to_dict()
    args.pop("page", None)

    def link(number):
        params = dict(args, page=number)
        return "?" + "&".join(f"{key}={value}" for key, value in params.items())

    return {
        "rows": items[start:start + per_page],
        "page": page,
        "pages": pages,
        "total": total,
        "prev": link(page - 1) if page > 1 else None,
        "next": link(page + 1) if page < pages else None,
    }
