"""Только чтение: проверка соединения с Firestore без записи тестовых документов."""

from app import firebase

db = firebase.get_db()
count = sum(1 for _ in db.collection("users").limit(1).stream())
print("Firestore доступен. Проект:", firebase.get_app().project_id)
print("Коллекция users:", "есть данные" if count else "пуста")
