"""Приведение дат демо-данных к реалистичным относительно сегодняшнего дня.

Пробный запуск: python tools/realistic_dates.py
Применение:    python tools/realistic_dates.py --apply

Трогает только записи, созданные seed-скриптами. Администратор и реальные данные не меняются.
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import repository  # noqa: E402
from tools.clear_demo_data import targets  # noqa: E402
from tools.seed_demo_data import CLIENTS, PARTS, VEHICLES, WORKS  # noqa: E402
from tools.seed_staff import STAFF  # noqa: E402

STATUS_AGE_DAYS = {
    "Новая": 0,
    "На диагностике": 1,
    "Ожидает согласования": 3,
    "Согласована": 5,
    "В работе": 7,
    "Готово": 21,
    "Выдано": 35,
    "Отменена": 14,
}
CLIENT_AGES = [235, 190, 145, 95, 55]
VEHICLE_AGES = [232, 187, 142, 92, 52, 20]


def ago(days=0, hours=0):
    moment = datetime.now(timezone.utc) - timedelta(days=days, hours=hours)
    return moment.isoformat(timespec="seconds")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="записать даты в Firestore")
    args = parser.parse_args()

    found = targets()
    clients = sorted(found["clients"])
    vehicles = sorted(found["vehicles"])
    requests = sorted(found["requests"])
    movements = sorted(found["stock_movements"])

    plan = []
    client_dates = {}
    for index, doc_id in enumerate(clients):
        value = ago(days=CLIENT_AGES[index % len(CLIENT_AGES)])
        client_dates[doc_id] = value
        plan.append(("clients", doc_id, value))

    for index, doc_id in enumerate(vehicles):
        plan.append(("vehicles", doc_id, ago(days=VEHICLE_AGES[index % len(VEHICLE_AGES)])))

    for doc_id in found["work_catalog"]:
        plan.append(("work_catalog", doc_id, ago(days=400)))
    for doc_id in found["parts"]:
        plan.append(("parts", doc_id, ago(days=330)))

    request_dates = {}
    for index, doc_id in enumerate(requests):
        item = repository.get_doc("requests", doc_id)
        days = STATUS_AGE_DAYS.get(item.get("status"), 10)
        value = ago(days=days, hours=index * 3)
        request_dates[doc_id] = value
        plan.append(("requests", doc_id, value))
        history = list(item.get("history", []))
        for event_index, event in enumerate(history):
            event["created_at"] = ago(days=days, hours=index * 3 - event_index * 2)
        plan.append(("requests_history", doc_id, history))

    part_dates = {doc_id: ago(days=330) for doc_id in found["parts"]}
    for doc_id in movements:
        item = repository.get_doc("stock_movements", doc_id)
        if item.get("request_id") in request_dates:
            value = request_dates[item["request_id"]]
        else:
            value = part_dates.get(item.get("part_id"), ago(days=330))
        plan.append(("stock_movements", doc_id, value))

    staff_emails = {item[1] for item in STAFF}
    for item in repository.docs("users"):
        if item["id"] in found["users"] or item.get("email") in staff_emails:
            plan.append(("users", item["id"], ago(days=180 + len(item["id"]) % 90)))

    print("Запланировано изменений:", len(plan))
    for name, doc_id, value in plan[:8]:
        print(f"  {name}/{doc_id[:8]} -> {value if isinstance(value, str) else str(len(value)) + ' событий'}")

    if not args.apply:
        print("\nПробный запуск. Добавьте --apply для записи.")
        return

    for name, doc_id, value in plan:
        if name == "requests_history":
            repository.update_doc("requests", doc_id, {"history": value})
        else:
            repository.update_doc(name, doc_id, {
                "created_at": value,
                "updated_at": value
            })
    # Для завершённых демо-заявок добавляем оплату, если её ещё нет:
    # выручка на главной и в отчётах будет показывать реальные суммы.
    for doc_id in requests:
        item = repository.get_doc("requests", doc_id)
        if item.get("status") not in ("Выдано", "Готово"):
            continue
        if any(p.get("request_id") == doc_id for p in repository.docs("payments")):
            continue
        repository.create_doc("payments", {
            "request_id": doc_id,
            "amount": item.get("total", "0"),
            "method": "Карта",
            "paid_at": item.get("created_at", ago(days=1)),
            "user_id": "seed",
            "created_at": item.get("created_at", ago(days=1))
        })
    print("\nДаты и демо-оплаты обновлены.")


if __name__ == "__main__":
    main()
