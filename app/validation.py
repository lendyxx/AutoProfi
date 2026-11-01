"""Серверная валидация и работа с деньгами без float."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

VIN_ALLOWED = set("ABCDEFGHJKLMNPRSTUVWXYZ0123456789")
VIN_LENGTH = 17


def parse_money(value):
    try:
        amount = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, AttributeError):
        raise ValueError("Некорректная денежная сумма")
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Сумма должна быть положительным числом")
    return amount.quantize(Decimal("0.01"))


def parse_int(value, minimum=0):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("Ожидается целое число")
    if number < minimum:
        raise ValueError(f"Значение должно быть не меньше {minimum}")
    return number


def validate_vin(value):
    vin = str(value or "").strip().upper()
    if len(vin) != VIN_LENGTH:
        raise ValueError("VIN должен содержать ровно 17 символов")
    invalid = set(vin) - VIN_ALLOWED
    if invalid:
        raise ValueError(
            "VIN содержит недопустимые символы: " + ", ".join(sorted(invalid))
            + " (I, O, Q не используются)"
        )
    return vin


def validate_year(value):
    year = parse_int(value, 1900)
    max_year = datetime.now(timezone.utc).year + 1
    if year > max_year:
        raise ValueError(f"Год выпуска не может быть больше {max_year}")
    return year


def safe_csv(value):
    """Нейтрализация формул при экспорте в Excel."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text
