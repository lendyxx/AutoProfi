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


def add_request_item(request_id, kind, item, user_id, part_id=None):
    """Атомарно добавить работу/запчасть в заявку. Для запчасти — списание со склада
    и запись движения. Защита от двойного списания: уникальный line_id + транзакция."""
    if kind not in ("works", "parts"):
        raise ValueError("Некорректный тип позиции")

    db = firebase.get_db()
    ref = db.collection("requests").document(str(request_id))

    @firestore.transactional
    def apply(transaction):
        snapshot = ref.get(transaction=transaction)
        if not snapshot.exists:
            raise LookupError("Заявка не найдена")
        item_doc = snapshot.to_dict() or {}
        if item_doc.get("status") in ("Выдано", "Отменена"):
            raise ValueError("Заявка закрыта, изменение состава работ запрещено")

        items = list(item_doc.get(kind, []))
        if any(line.get("line_id") == item["line_id"] for line in items):
            raise ValueError("Позиция уже добавлена (повторное списание запрещено)")
        items.append(item)

        history = list(item_doc.get("history", []))
        history.append({
            "event": f"add_{kind}",
            "name": item.get("name", ""),
            "quantity": item.get("quantity"),
            "user_id": user_id,
            "created_at": now_iso()
        })
        updates = {kind: items, "history": history, "updated_at": now_iso()}
        if kind == "parts":
            part_ref = db.collection("parts").document(str(part_id))
            part_snap = part_ref.get(transaction=transaction)
            if not part_snap.exists:
                raise LookupError("Запчасть не найдена")
            part = part_snap.to_dict() or {}
            quantity = int(item["quantity"])
            current = int(part.get("quantity", 0))
            if current < quantity:
                raise ValueError("Недостаточно запчастей на складе")
            transaction.update(part_ref, {"quantity": current - quantity})
            transaction.set(db.collection("stock_movements").document(), {
                "part_id": str(part_id),
                "part_name": part.get("name", ""),
                "article": part.get("article", ""),
                "type": "Списание",
                "quantity": quantity,
                "comment": f"Списание по заявке {request_id}",
                "request_id": str(request_id),
                "user_id": user_id,
                "created_at": now_iso()
            })

        works = items if kind == "works" else list(item_doc.get("works", []))
        parts = items if kind == "parts" else list(item_doc.get("parts", []))
        total_works = sum_decimal(line.get("amount", "0") for line in works)
        total_parts = sum_decimal(line.get("amount", "0") for line in parts)
        updates.update({
            "total_works": str(total_works),
            "total_parts": str(total_parts),
            "total": str(total_works + total_parts)
        })
        transaction.update(ref, updates)

    apply(db.transaction())


def change_request_status(request_id, new_status, user_id):
    """Атомарное изменение статуса с записью в историю заявки."""
    db = firebase.get_db()
    ref = db.collection("requests").document(str(request_id))

    @firestore.transactional
    def apply(transaction):
        snapshot = ref.get(transaction=transaction)
        if not snapshot.exists:
            raise LookupError("Заявка не найдена")
        item = snapshot.to_dict() or {}
        history = list(item.get("history", []))
        history.append({
            "event": "status",
            "from": item.get("status", ""),
            "to": new_status,
            "user_id": user_id,
            "created_at": now_iso()
        })
        transaction.update(ref, {
            "status": new_status,
            "history": history,
            "updated_at": now_iso()
        })

    apply(db.transaction())
