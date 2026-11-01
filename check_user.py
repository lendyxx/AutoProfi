"""Диагностика профиля пользователя: python check_user.py <email>"""

import sys

from app import firebase, repository

if len(sys.argv) != 2:
    raise SystemExit("Использование: python check_user.py <email>")

email = sys.argv[1].strip()
user = firebase.get_auth().get_user_by_email(email, app=firebase.get_app())
profile = repository.get_doc("users", user.uid)

print("Проект:", firebase.get_app().project_id)
print("UID:", user.uid)
print("Профиль в Firestore:", "найден" if profile else "не найден")
if profile:
    print("Роль:", profile.get("role"))
    print("Активен:", profile.get("active"))
