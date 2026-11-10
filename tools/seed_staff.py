"""Создание демонстрационных сотрудников в Firebase Authentication и Firestore.

Запуск: python tools/seed_staff.py
Пароли сохраняются в exports/staff_credentials.json (папка исключена из Git).
Скрипт не трогает существующего администратора и не понижает чужие роли.
"""

import json
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import firebase, repository  # noqa: E402

STAFF = [
    ("Алексей Орлов", "receptionist@autoprofi.ru", "receptionist", "+79001112233"),
    ("Андрей Соколов", "mechanic@autoprofi.ru", "mechanic", "+79002223344"),
    ("Иван Петров", "storekeeper@autoprofi.ru", "storekeeper", "+79003334455"),
    ("Дмитрий Смирнов", "director@autoprofi.ru", "director", "+79004445566"),
]


def main():
    auth = firebase.get_auth()
    credentials_file = ROOT / "exports" / "staff_credentials.json"
    if credentials_file.exists():
        saved = json.loads(credentials_file.read_text(encoding="utf-8"))
    else:
        saved = {}

    for name, email, role, phone in STAFF:
        password = saved.get(email, {}).get("password") or secrets.token_urlsafe(12)
        try:
            user = auth.get_user_by_email(email, app=firebase.get_app())
        except Exception:
            user = auth.create_user(
                email=email, password=password, display_name=name,
                app=firebase.get_app()
            )

        profile = repository.get_doc("users", user.uid)
        if profile and profile.get("role") == "admin":
            print(f"{email}: администратор не изменён")
            continue

        if profile:
            repository.update_doc("users", user.uid, {
                "name": name, "email": email, "phone": phone,
                "role": role, "active": True
            })
        else:
            repository.set_doc("users", user.uid, {
                "uid": user.uid, "name": name, "email": email, "phone": phone,
                "role": role, "active": True,
                "created_at": repository.now_iso()
            })
        if user.disabled:
            auth.update_user(user.uid, disabled=False, app=firebase.get_app())

        saved[email] = {"password": password, "role": role, "name": name}
        print(f"{email}: роль {role}, UID {user.uid[:12]}")

    credentials_file.parent.mkdir(parents=True, exist_ok=True)
    credentials_file.write_text(
        json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    mechanics = [
        doc for doc in repository.docs("users")
        if doc.get("role") == "mechanic" and doc.get("active") is True
    ]
    if mechanics:
        for request in repository.docs("requests"):
            if request.get("assignee_id"):
                continue
            history = list(request.get("history", []))
            history.append({
                "event": "assigned", "name": mechanics[0]["name"],
                "user_id": "seed", "created_at": repository.now_iso()
            })
            repository.update_doc("requests", request["id"], {
                "assignee_id": mechanics[0]["id"], "history": history
            })
    print("Сотрудники добавлены, заявки с пустым исполнителем обновлены.")


if __name__ == "__main__":
    main()
