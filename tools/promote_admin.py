"""Назначение первого администратора по реальному email из Firebase Authentication.

Использование (PowerShell, из корня проекта):
    python tools/promote_admin.py user@example.com

Скрипт не создаёт выдуманных пользователей: email должен существовать в Firebase Auth.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import firebase, repository  # noqa: E402


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Использование: python tools/promote_admin.py <email>")

    email = sys.argv[1].strip()
    user = firebase.get_auth().get_user_by_email(email, app=firebase.get_app())
    profile = repository.get_doc("users", user.uid)

    if profile:
        repository.update_doc("users", user.uid, {"role": "admin", "active": True})
    else:
        repository.set_doc("users", user.uid, {
            "uid": user.uid,
            "name": user.display_name or email.split("@")[0],
            "email": email,
            "phone": "",
            "role": "admin",
            "active": True,
            "created_at": repository.now_iso()
        })
    print(f"Администратор назначен: {email} (UID {user.uid})")


if __name__ == "__main__":
    main()
