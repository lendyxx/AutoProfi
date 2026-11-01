"""Подготовка Firestore-документов для шаблонов."""

from datetime import datetime
from decimal import Decimal

from flask import g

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


def catalogs():
    if not hasattr(g, "catalogs"):
        g.catalogs = {
            "clients": {item["id"]: item for item in repository.docs("clients")},
            "vehicles": {item["id"]: item for item in repository.docs("vehicles")},
            "users": {item["id"]: item for item in repository.docs("users")},
            "parts": {item["id"]: item for item in repository.docs("parts")},
            "works": {item["id"]: item for item in repository.docs("work_catalog")},
        }
    return g.catalogs


def enrich_request(item):
    cat = catalogs()
    client = cat["clients"].get(item.get("client_id"), {})
    vehicle = cat["vehicles"].get(item.get("vehicle_id"), {})
    assignee = cat["users"].get(item.get("assignee_id"), {})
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
