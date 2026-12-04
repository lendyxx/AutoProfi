from decimal import Decimal

import pytest

from app import repository


def make_request(env):
    env.login("admin", "admin")
    repository.create_doc("clients", {"name": "Клиент", "phone": "+70000000000"})
    client_id = next(iter(repository.docs("clients")))["id"]
    repository.create_doc("vehicles", {
        "client_id": client_id, "brand": "Toyota", "model": "Camry",
        "year": 2020, "plate": "А123АА39", "vin": "JTNB11HK303012345"
    })
    vehicle_id = next(iter(repository.docs("vehicles")))["id"]
    response = env.post("/requests/create", {
        "client_id": client_id, "vehicle_id": vehicle_id,
        "problem": "Шум в двигателе"
    })
    assert response.status_code == 302
    return next(iter(repository.docs("requests")))["id"]


def test_cost_calculation_with_discount(env):
    request_id = make_request(env)
    repository.create_doc("work_catalog", {
        "name": "Замена масла", "price": "1200.00", "duration": 1.0
    })
    work_id = next(iter(repository.docs("work_catalog")))["id"]
    env.post(f"/requests/{request_id}/work", {"work_id": work_id, "quantity": "1"})
    env.post(f"/requests/{request_id}/discount", {
        "percent": "10", "reason": "Постоянный клиент"
    })
    item = repository.get_doc("requests", request_id)
    assert item["subtotal"] == "1200.00"
    assert item["discount_amount"] == "120.00"
    assert item["total"] == "1080.00"


def test_discount_requires_director_or_admin(env):
    request_id = make_request(env)
    env.login("receptionist", "receptionist")
    response = env.post(f"/requests/{request_id}/discount", {
        "percent": "10", "reason": "Своя скидка"
    })
    assert response.status_code == 403
    item = repository.get_doc("requests", request_id)
    assert item["discount_percent"] == "0"
    assert item["discount_reason"] == ""


def test_reservation_and_write_off(env):
    request_id = make_request(env)
    repository.create_doc("parts", {
        "name": "Фильтр", "article": "OF-1", "category": "Фильтры",
        "quantity": 5, "reserved": 0, "min_quantity": 1,
        "purchase_price": "100.00", "sale_price": "450.00"
    })
    part_id = next(iter(repository.docs("parts")))["id"]
    env.post(f"/requests/{request_id}/part", {"part_id": part_id, "quantity": "2"})

    # До согласования склад не тронут.
    assert repository.get_doc("parts", part_id)["quantity"] == 5

    for status in ("На диагностике", "Ожидает согласования", "Согласована"):
        env.post(f"/requests/{request_id}/update", {"status": status})

    part = repository.get_doc("parts", part_id)
    assert part["reserved"] == 2
    assert part["quantity"] == 5
    movements = list(repository.docs("stock_movements"))
    assert len(movements) == 1
    assert movements[0]["type"] == "Резерв"
    assert movements[0]["request_id"] == request_id

    # Полная оплата перед выдачей.
    repository.add_payment(request_id, Decimal("900.00"), "Карта", "admin")
    env.post(f"/requests/{request_id}/update", {"status": "В работе"})
    env.post(f"/requests/{request_id}/update", {"status": "Готово"})
    env.post(f"/requests/{request_id}/update", {"status": "Выдано"})

    part = repository.get_doc("parts", part_id)
    assert part["quantity"] == 3
    assert part["reserved"] == 0
    assert repository.get_doc("requests", request_id)["status"] == "Выдано"
    write_off = [
        move for move in repository.docs("stock_movements")
        if move["type"] == "Списание"
    ]
    assert len(write_off) == 1
    assert write_off[0]["request_id"] == request_id


def test_cannot_deliver_without_payment(env):
    request_id = make_request(env)
    repository.create_doc("work_catalog", {
        "name": "Диагностика", "price": "100.00", "duration": 1.0
    })
    work_id = next(iter(repository.docs("work_catalog")))["id"]
    env.post(f"/requests/{request_id}/work", {"work_id": work_id, "quantity": "1"})
    for status in ("На диагностике", "Ожидает согласования", "Согласована", "В работе", "Готово"):
        env.post(f"/requests/{request_id}/update", {"status": status})
    response = env.post(f"/requests/{request_id}/update", {"status": "Выдано"})
    assert response.status_code == 302
    assert repository.get_doc("requests", request_id)["status"] == "Готово"


def test_role_access(env):
    env.login("mechanic", "mechanic")
    assert env.client.get("/parts/").status_code == 403
    assert env.client.get("/requests/").status_code == 200
    assert env.post("/clients/create", {}).status_code == 403

    env.login("storekeeper", "storekeeper")
    assert env.client.get("/parts/").status_code == 200
    assert env.client.get("/employees/").status_code == 403
