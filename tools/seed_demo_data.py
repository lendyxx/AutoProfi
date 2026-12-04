"""Однократное заполнение пустых справочников демонстрационными данными.

Запуск: python tools/seed_demo_data.py --apply
Без --apply ничего не пишет. Скрипт НЕ трогает непустые коллекции и не удаляет данные.
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import repository  # noqa: E402

CLIENTS = [
    ("Александр Иванов", "+79001234567", "ivanov@example.com"),
    ("Дмитрий Смирнов", "+79002223344", "smirnov@example.com"),
    ("Сергей Петров", "+79003334455", "petrov@example.com"),
    ("Анна Кузнецова", "+79004445566", "kuznetsova@example.com"),
    ("Михаил Волков", "+79005556677", "volkov@example.com"),
]

VEHICLES = [
    (0, "Toyota", "Camry", 2018, "А123АА39", "JTNB11HK303012345"),
    (1, "BMW", "3 Series", 2020, "В456ВВ39", "WBA8E9G50GNU12345"),
    (2, "Volkswagen", "Polo", 2016, "С789СС39", "WVWZZZ6RZGY123456"),
    (3, "Kia", "Cerato", 2019, "Д321ДД39", "KMHL401AA9U123456"),
    (4, "Geely", "Atlas", 2021, "Е654ЕЕ39", "LGBH12E21GY123456"),
    (0, "Land Rover", "Range Rover", 2017, "Т987ТТ39", "SALSJAAN9A0123456"),
]

WORKS = [
    ("Замена моторного масла", "Двигатель", "Слив старого и залив нового масла", "1500.00", 1.0),
    ("Замена тормозных колодок", "Тормозная система", "Замена передних или задних колодок", "2500.00", 1.5),
    ("Диагностика подвески", "Ходовая часть", "Проверка состояния элементов подвески", "1200.00", 1.0),
    ("Компьютерная диагностика", "Электрика", "Считывание и анализ ошибок электронных систем", "1800.00", 1.0),
    ("Замена воздушного фильтра", "Двигатель", "Демонтаж старого и установка нового фильтра", "700.00", 0.5),
    ("Развал-схождение", "Ходовая часть", "Регулировка углов установки колёс", "3000.00", 1.5),
]

PARTS = [
    ("Масляный фильтр", "OF-1001", "Фильтры", 25, 5, "450.00", "750.50"),
    ("Тормозные колодки передние", "BR-2045", "Тормозная система", 12, 5, "1800.00", "2600.00"),
    ("Воздушный фильтр", "AF-3012", "Фильтры", 18, 5, "500.00", "850.00"),
    ("Свеча зажигания", "SP-4020", "Двигатель", 30, 8, "350.00", "600.00"),
    ("Тормозная жидкость", "BF-5010", "Тормозная система", 12, 3, "650.00", "950.00"),
    ("Масло моторное 5W-30, 4л", "OL-5030", "Расходные материалы", 20, 4, "2200.00", "3100.00"),
    ("Аккумулятор 60Ah", "BT-0060", "Электрика", 6, 2, "4500.00", "6200.00"),
    ("Ремень ГРМ", "TB-1120", "Двигатель", 7, 2, "2800.00", "3900.00"),
]

def ago(days=0, hours=0):
    moment = datetime.now(timezone.utc) - timedelta(days=days, hours=hours)
    return moment.isoformat(timespec="seconds")


REQUESTS = [
    ("Новая", 0, 0, "Посторонний шум в двигателе", ago(hours=4), [(0, 1), (5, 1)], []),
    ("На диагностике", 1, 1, "Проверка ходовой части", ago(days=1), [(2, 1)], []),
    ("Ожидает согласования", 2, 2, "Замена масла и фильтров", ago(days=3), [(0, 1), (4, 1)], [(0, 1), (5, 1)]),
    ("В работе", 3, 3, "Замена тормозных колодок", ago(days=7), [(1, 1)], [(1, 1), (4, 1)]),
    ("Выдано", 4, 4, "Компьютерная диагностика", ago(days=35), [(3, 1)], []),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="записать данные в Firestore")
    args = parser.parse_args()
    if not args.apply:
        print("Пробный запуск. Добавьте --apply для записи в Firestore.")
        return

    client_ids = []
    if not list(repository.docs("clients")):
        for name, phone, email in CLIENTS:
            client_ids.append(repository.create_doc("clients", {
                "name": name, "phone": phone, "email": email,
                "created_at": ago(days=235)
            }))
        print("Клиенты: добавлено", len(client_ids))
    else:
        client_ids = [doc["id"] for doc in repository.docs("clients")]
        print("Клиенты: уже есть, пропущено")

    vehicle_ids = []
    if not list(repository.docs("vehicles")):
        for index, brand, model, year, plate, vin in VEHICLES:
            vehicle_ids.append(repository.create_doc("vehicles", {
                "client_id": client_ids[index], "brand": brand, "model": model,
                "year": year, "plate": plate, "vin": vin,
                "created_at": ago(days=230)
            }))
        print("Автомобили: добавлено", len(vehicle_ids))
    else:
        vehicle_ids = [doc["id"] for doc in repository.docs("vehicles")]
        print("Автомобили: уже есть, пропущено")

    work_ids = []
    if not list(repository.docs("work_catalog")):
        for name, category, description, price, duration in WORKS:
            work_ids.append(repository.create_doc("work_catalog", {
                "name": name, "category": category, "description": description,
                "price": price, "duration": duration,
                "created_at": ago(days=400)
            }))
        print("Работы: добавлено", len(work_ids))
    else:
        work_ids = [doc["id"] for doc in repository.docs("work_catalog")]
        print("Работы: уже есть, пропущено")

    part_ids = []
    if not list(repository.docs("parts")):
        for name, article, category, quantity, minimum, purchase, sale in PARTS:
            part_id = repository.create_doc("parts", {
                "name": name, "article": article, "category": category,
                "quantity": quantity, "reserved": 0, "min_quantity": minimum,
                "purchase_price": purchase, "sale_price": sale,
                "created_at": ago(days=330)
            })
            part_ids.append(part_id)
            repository.create_doc("stock_movements", {
                "part_id": part_id, "part_name": name, "article": article,
                "type": "Поступление", "quantity": quantity,
                "comment": "Начальный остаток",
                "request_id": "", "user_id": "seed",
                "created_at": ago(days=330)
            })
        print("Запчасти: добавлено", len(part_ids))
    else:
        part_ids = [doc["id"] for doc in repository.docs("parts")]
        print("Запчасти: уже есть, пропущено")

    mechanics = [
        doc for doc in repository.docs("users")
        if doc.get("role") == "mechanic" and doc.get("active") is True
    ]
    assignee_id = mechanics[0]["id"] if mechanics else ""

    if not list(repository.docs("requests")):
        works = {doc["id"]: doc for doc in repository.docs("work_catalog")}
        parts = {doc["id"]: doc for doc in repository.docs("parts")}
        for status, client_index, vehicle_index, problem, created_at, request_works, request_parts in REQUESTS:
            lines_works = []
            total_works = Decimal("0")
            for work_index, quantity in request_works:
                work = works[work_ids[work_index]]
                amount = (Decimal(work["price"]) * quantity).quantize(Decimal("0.01"))
                total_works += amount
                lines_works.append({
                    "line_id": f"seed-w-{work_ids[work_index]}-{quantity}",
                    "work_id": work_ids[work_index], "name": work["name"],
                    "price": work["price"], "quantity": quantity, "amount": str(amount)
                })

            lines_parts = []
            total_parts = Decimal("0")
            for part_index, quantity in request_parts:
                part = parts[part_ids[part_index]]
                amount = (Decimal(part["sale_price"]) * quantity).quantize(Decimal("0.01"))
                total_parts += amount
                lines_parts.append({
                    "line_id": f"seed-p-{part_ids[part_index]}-{quantity}",
                    "part_id": part_ids[part_index], "name": part["name"],
                    "price": part["sale_price"], "quantity": quantity, "amount": str(amount)
                })
                repository.apply_stock_movement(
                    part_ids[part_index], "Списание", quantity,
                    "Списание по демонстрационной заявке", "seed"
                )

            request_id = repository.create_doc("requests", {
                "client_id": client_ids[client_index],
                "vehicle_id": vehicle_ids[vehicle_index],
                "assignee_id": assignee_id,
                "problem": problem,
                "status": status,
                "diagnosis": "Диагностика выполнена, работы согласованы." if status != "Новая" else "",
                "works": lines_works,
                "parts": lines_parts,
                "total_works": str(total_works.quantize(Decimal("0.01"))),
                "total_parts": str(total_parts.quantize(Decimal("0.01"))),
                "total": str((total_works + total_parts).quantize(Decimal("0.01"))),
                "history": [{"event": "created", "user_id": "seed", "created_at": created_at}],
                "created_at": created_at,
                "updated_at": created_at
            })
            if status in ("Выдано", "Готово"):
                repository.create_doc("payments", {
                    "request_id": request_id,
                    "amount": str((total_works + total_parts).quantize(Decimal("0.01"))),
                    "method": "Карта",
                    "paid_at": created_at,
                    "user_id": "seed",
                    "created_at": created_at
                })
        print("Заявки: добавлено", len(REQUESTS))
    else:
        print("Заявки: уже есть, пропущено")

    print("Готово. Существующие данные не изменялись.")


if __name__ == "__main__":
    main()
