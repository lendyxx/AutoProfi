"""Удаление демонстрационных записей, созданных seed-скриптами.

Пробный запуск: python tools/clear_demo_data.py
Применение:     python tools/clear_demo_data.py --apply
Удаление учётных записей Firebase Auth: добавить --delete-auth

Скрипт НЕ трогает администратора и не удаляет коллекции целиком.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import firebase, repository  # noqa: E402
from tools.seed_demo_data import CLIENTS, PARTS, VEHICLES, WORKS  # noqa: E402
from tools.seed_staff import STAFF  # noqa: E402


def targets():
    client_names = {item[0] for item in CLIENTS}
    vins = {item[5] for item in VEHICLES}
    work_names = {item[0] for item in WORKS}
    articles = {item[1] for item in PARTS}
    staff_emails = {item[1] for item in STAFF}

    found = {name: [] for name in (
        "users", "clients", "vehicles", "work_catalog", "parts",
        "stock_movements", "requests", "payments"
    )}

    for item in repository.docs("clients"):
        if item.get("name") in client_names:
            found["clients"].append(item["id"])

    for item in repository.docs("vehicles"):
        if item.get("vin") in vins:
            found["vehicles"].append(item["id"])

    for item in repository.docs("work_catalog"):
        if item.get("name") in work_names:
            found["work_catalog"].append(item["id"])

    for item in repository.docs("parts"):
        if item.get("article") in articles:
            found["parts"].append(item["id"])

    for item in repository.docs("stock_movements"):
        if item.get("user_id") == "seed" or item.get("comment") == "Начальный остаток":
            found["stock_movements"].append(item["id"])

    for item in repository.docs("requests"):
        if any(event.get("user_id") == "seed" for event in item.get("history", [])):
            found["requests"].append(item["id"])

    for item in repository.docs("payments"):
        if item.get("request_id") in found["requests"]:
            found["payments"].append(item["id"])

    for item in repository.docs("users"):
        if item.get("email") in staff_emails and item.get("role") != "admin":
            found["users"].append(item["id"])

    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="фактически удалить записи")
    parser.add_argument("--delete-auth", action="store_true",
                        help="также удалить учётные записи из Firebase Authentication")
    args = parser.parse_args()

    found = targets()
    print("Найдено демонстрационных записей:")
    for name, ids in found.items():
        print(f"  {name}: {len(ids)}")

    if not args.apply:
        print("\nПробный запуск. Добавьте --apply для удаления.")
        return

    total = 0
    for name, ids in found.items():
        for doc_id in ids:
            if name == "users" and args.delete_auth:
                try:
                    firebase.get_auth().delete_user(doc_id, app=firebase.get_app())
                except Exception as error:
                    print(f"Не удалось удалить из Auth {doc_id}: {error}")
            repository.delete_doc(name, doc_id)
            total += 1

    print(f"\nУдалено записей: {total}")
    if found["users"] and not args.delete_auth:
        print("Профили удалены из Firestore, но учётные записи остались в Firebase Auth.")
        print("Для удаления их запустите скрипт с --delete-auth.")


if __name__ == "__main__":
    main()
