"""Единственный слой доступа к Firestore. Никаких списков в памяти."""

from datetime import datetime, timezone
from decimal import Decimal

from google.cloud import firestore

from app import firebase


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def collection(name):
    return firebase.get_db().collection(name)


def docs(name):
    for doc in collection(name).stream():
        yield {**(doc.to_dict() or {}), "id": doc.id}


def count_docs(name):
    return sum(1 for _ in collection(name).stream())


def get_doc(name, doc_id):
    doc = collection(name).document(str(doc_id)).get()
    if not doc.exists:
        return None
    return {**(doc.to_dict() or {}), "id": doc.id}


def create_doc(name, data):
    ref = collection(name).document()
    ref.set(data)
    return ref.id


def set_doc(name, doc_id, data, merge=False):
    collection(name).document(str(doc_id)).set(data, merge=merge)


def update_doc(name, doc_id, data):
    collection(name).document(str(doc_id)).update(data)


def delete_doc(name, doc_id):
    collection(name).document(str(doc_id)).delete()


def sum_decimal(values):
    total = Decimal("0")
    for value in values:
        total += Decimal(str(value or "0"))
    return total.quantize(Decimal("0.01"))


def create_part_with_movement(data, user_id):
    """Атомарно: запчасть и Movement начального остатка."""
    db = firebase.get_db()
    part_ref = db.collection("parts").document()
    movement_ref = db.collection("stock_movements").document()

    @firestore.transactional
    def apply(transaction):
        transaction.set(part_ref, data)
        if int(data.get("quantity", 0)):
            transaction.set(movement_ref, {
                "part_id": part_ref.id,
                "part_name": data.get("name", ""),
                "article": data.get("article", ""),
                "type": "Поступление",
                "quantity": int(data["quantity"]),
                "comment": "Начальный остаток",
                "request_id": "",
                "user_id": user_id,
                "created_at": now_iso()
            })

    apply(db.transaction())
    return part_ref.id


def _stock_transaction(transaction, part_ref, movement_ref, delta, movement):
    snapshot = part_ref.get(transaction=transaction)
    if not snapshot.exists:
        raise LookupError("Запчасть не найдена")
    quantity = int((snapshot.to_dict() or {}).get("quantity", 0))
    if quantity + delta < 0:
        raise ValueError("Недостаточно запчастей на складе")
    transaction.update(part_ref, {"quantity": quantity + delta})
    transaction.set(movement_ref, movement)


def apply_stock_movement(part_id, movement_type, quantity, comment, user_id):
    """Атомарно: обновить остаток и записать движение в Firestore."""
    if movement_type not in ("Поступление", "Списание"):
        raise ValueError("Неизвестный тип операции")
    quantity = int(quantity)
    if quantity <= 0:
        raise ValueError("Количество должно быть больше нуля")

    db = firebase.get_db()
    part_ref = db.collection("parts").document(str(part_id))
    movement_ref = db.collection("stock_movements").document()

    @firestore.transactional
    def apply(transaction):
        part = part_ref.get(transaction=transaction)
        if not part.exists:
            raise LookupError("Запчасть не найдена")
        data = part.to_dict() or {}
        delta = quantity if movement_type == "Поступление" else -quantity
        _stock_transaction(transaction, part_ref, movement_ref, delta, {
            "part_id": str(part_id),
            "part_name": data.get("name", ""),
            "article": data.get("article", ""),
            "type": movement_type,
            "quantity": quantity,
            "comment": comment or "Без комментария",
            "user_id": user_id,
            "created_at": now_iso()
        })

    apply(db.transaction())
    return movement_ref.id


def list_stock_movements(limit=10):
    items = list(docs("stock_movements"))
    items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return items[:limit]


def recalculate_totals(item):
    """Пересчёт суммы заказа-наряда с учётом скидки и копеек."""
    total_works = sum_decimal(line.get("amount", "0") for line in item.get("works", []))
    total_parts = sum_decimal(line.get("amount", "0") for line in item.get("parts", []))
    subtotal = total_works + total_parts
    percent = Decimal(str(item.get("discount_percent") or "0"))
    discount = (subtotal * percent / Decimal("100")).quantize(Decimal("0.01"))
    return {
        "total_works": str(total_works),
        "total_parts": str(total_parts),
        "subtotal": str(subtotal),
        "discount_amount": str(discount),
        "total": str(subtotal - discount)
    }


def _movement(transaction, db, part_id, movement_type, quantity, request_id, user_id, comment):
    part_ref = db.collection("parts").document(str(part_id))
    part = (part_ref.get(transaction=transaction).to_dict() or {})
    transaction.set(db.collection("stock_movements").document(), {
        "part_id": str(part_id),
        "part_name": part.get("name", ""),
        "article": part.get("article", ""),
        "type": movement_type,
        "quantity": quantity,
        "comment": comment,
        "request_id": str(request_id),
        "user_id": user_id,
        "created_at": now_iso()
    })
    return part_ref, part


def _reserve_parts(transaction, db, item, user_id):
    for line in item.get("parts", []):
        part_ref, part = _movement(
            transaction, db, line.get("part_id"), "Резерв", int(line["quantity"]),
            item["id"], user_id, "Резерв по заявке"
        )
        available = int(part.get("quantity", 0)) - int(part.get("reserved", 0))
        if available < int(line["quantity"]):
            raise ValueError(f"Недостаточно запчастей «{line.get('name', '')}» для резерва")
        transaction.update(part_ref, {
            "reserved": int(part.get("reserved", 0)) + int(line["quantity"])
        })


def _release_parts(transaction, db, item, user_id):
    for line in item.get("parts", []):
        part_ref, part = _movement(
            transaction, db, line.get("part_id"), "Снятие резерва", int(line["quantity"]),
            item["id"], user_id, "Снятие резерва по заявке"
        )
        reserved = max(0, int(part.get("reserved", 0)) - int(line["quantity"]))
        transaction.update(part_ref, {"reserved": reserved})


def _write_off_parts(transaction, db, item, user_id):
    for line in item.get("parts", []):
        part_ref, part = _movement(
            transaction, db, line.get("part_id"), "Списание", int(line["quantity"]),
            item["id"], user_id, "Списание при выдаче автомобиля"
        )
        quantity = int(part.get("quantity", 0)) - int(line["quantity"])
        reserved = max(0, int(part.get("reserved", 0)) - int(line["quantity"]))
        if quantity < 0:
            raise ValueError(f"Недостаточно запчастей «{line.get('name', '')}» на складе")
        transaction.update(part_ref, {"quantity": quantity, "reserved": reserved})


def add_request_item(request_id, kind, item, user_id, part_id=None):
    """Добавить работу/запчасть в заказ-наряд. Склад меняется только при
    согласовании (резерв) и выдаче (списание)."""
    if kind not in ("works", "parts"):
        raise ValueError("Некорректный тип позиции")

    db = firebase.get_db()
    ref = db.collection("requests").document(str(request_id))

    @firestore.transactional
    def apply(transaction):
        snapshot = ref.get(transaction=transaction)
        if not snapshot.exists:
            raise LookupError("Заявка не найдена")
        item_doc = {**(snapshot.to_dict() or {}), "id": str(request_id)}
        status = item_doc.get("status")
        if status in ("Выдано", "Отменена", "В работе", "Готово"):
            raise ValueError("Состав заказа можно менять только до начала работ")

        items = list(item_doc.get(kind, []))
        if any(line.get("line_id") == item["line_id"] for line in items):
            raise ValueError("Позиция уже добавлена")
        items.append(item)

        history = list(item_doc.get("history", []))
        updates = {kind: items, "updated_at": now_iso()}

        # Изменение согласованного заказа возвращает его на согласование.
        if status == "Согласована":
            _release_parts(transaction, db, item_doc, user_id)
            history.append({
                "event": "composition_changed",
                "old_total": item_doc.get("total", "0"),
                "reason": "Изменение состава после согласования",
                "user_id": user_id,
                "created_at": now_iso()
            })
            updates["status"] = "Ожидает согласования"

        history.append({
            "event": f"add_{kind}",
            "name": item.get("name", ""),
            "quantity": item.get("quantity"),
            "user_id": user_id,
            "created_at": now_iso()
        })
        updates["history"] = history
        updates.update(recalculate_totals({**item_doc, kind: items}))
        transaction.update(ref, updates)

    apply(db.transaction())


def remove_request_item(request_id, kind, line_id, user_id):
    """Удалить позицию из заказ-наряда с пересчётом и возвратом на согласование."""
    db = firebase.get_db()
    ref = db.collection("requests").document(str(request_id))

    @firestore.transactional
    def apply(transaction):
        snapshot = ref.get(transaction=transaction)
        if not snapshot.exists:
            raise LookupError("Заявка не найдена")
        item = {**(snapshot.to_dict() or {}), "id": str(request_id)}
        status = item.get("status")
        if status in ("Выдано", "Отменена", "В работе", "Готово"):
            raise ValueError("Состав заказа можно менять только до начала работ")
        items = [line for line in item.get(kind, []) if line.get("line_id") != line_id]
        if len(items) == len(item.get(kind, [])):
            raise LookupError("Позиция не найдена")

        history = list(item.get("history", []))
        updates = {kind: items, "updated_at": now_iso()}
        if status == "Согласована":
            _release_parts(transaction, db, item, user_id)
            history.append({
                "event": "composition_changed",
                "old_total": item.get("total", "0"),
                "reason": "Удаление позиции после согласования",
                "user_id": user_id,
                "created_at": now_iso()
            })
            updates["status"] = "Ожидает согласования"
        history.append({
            "event": f"remove_{kind}",
            "user_id": user_id,
            "created_at": now_iso()
        })
        updates["history"] = history
        updates.update(recalculate_totals({**item, kind: items}))
        transaction.update(ref, updates)

    apply(db.transaction())


def set_discount(request_id, percent, reason, user_id):
    """Скидку назначают только director и admin (проверка прав в маршруте)."""
    db = firebase.get_db()
    ref = db.collection("requests").document(str(request_id))

    @firestore.transactional
    def apply(transaction):
        snapshot = ref.get(transaction=transaction)
        if not snapshot.exists:
            raise LookupError("Заявка не найдена")
        item = {**(snapshot.to_dict() or {}), "id": str(request_id)}
        if item.get("status") in ("Выдано", "Отменена"):
            raise ValueError("Закрытый заказ нельзя изменять")
        history = list(item.get("history", []))
        updates = {
            "discount_percent": str(percent),
            "discount_reason": reason,
            "discount_by": user_id,
            "updated_at": now_iso()
        }
        if item.get("status") == "Согласована":
            _release_parts(transaction, db, item, user_id)
            updates["status"] = "Ожидает согласования"
            history.append({
                "event": "composition_changed",
                "old_total": item.get("total", "0"),
                "reason": "Изменение скидки после согласования",
                "user_id": user_id,
                "created_at": now_iso()
            })
        history.append({
            "event": "discount",
            "percent": str(percent),
            "reason": reason,
            "user_id": user_id,
            "created_at": now_iso()
        })
        updates["history"] = history
        updates.update(recalculate_totals({**item, **updates}))
        transaction.update(ref, updates)

    apply(db.transaction())


def add_payment(request_id, amount, method, user_id):
    """Оплата заказа: сумма, способ, дата и сотрудник."""
    return create_doc("payments", {
        "request_id": str(request_id),
        "amount": str(amount),
        "method": method,
        "paid_at": now_iso(),
        "user_id": user_id,
        "created_at": now_iso()
    })


def paid_total(request_id):
    return sum_decimal(
        payment.get("amount", "0")
        for payment in docs("payments")
        if payment.get("request_id") == str(request_id)
    )


def change_request_status(request_id, new_status, user_id):
    """Атомарное изменение статуса: резерв при согласовании, списание при выдаче."""
    db = firebase.get_db()
    ref = db.collection("requests").document(str(request_id))

    if new_status == "Выдано":
        item = get_doc("requests", request_id) or {}
        if paid_total(request_id) < Decimal(str(item.get("total", "0"))):
            raise ValueError("Статус «Выдано» доступен только после полной оплаты")

    @firestore.transactional
    def apply(transaction):
        snapshot = ref.get(transaction=transaction)
        if not snapshot.exists:
            raise LookupError("Заявка не найдена")
        item = {**(snapshot.to_dict() or {}), "id": str(request_id)}
        current = item.get("status", "")
        history = list(item.get("history", []))
        history.append({
            "event": "status",
            "from": current,
            "to": new_status,
            "old_total": item.get("total", "0"),
            "user_id": user_id,
            "created_at": now_iso()
        })
        updates = {
            "status": new_status,
            "history": history,
            "updated_at": now_iso()
        }
        if current == "Согласована" and new_status == "Отменена":
            _release_parts(transaction, db, item, user_id)
        if new_status == "Согласована":
            _reserve_parts(transaction, db, item, user_id)
        if new_status == "Выдано":
            _write_off_parts(transaction, db, item, user_id)
        transaction.update(ref, updates)

    apply(db.transaction())
