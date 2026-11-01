"""Ленивое подключение Firebase. Ошибка ключа возникает при первом обращении к БД,
а не при импорте, что позволяет запускать unit-тесты без рабочего ключа."""

from pathlib import Path

import firebase_admin
from firebase_admin import credentials, firestore, auth

from config import Config

BASE_DIR = Path(__file__).resolve().parent.parent

_firebase_app = None
_db = None


def get_app():
    global _firebase_app
    if _firebase_app is None:
        try:
            _firebase_app = firebase_admin.get_app()
        except ValueError:
            path = BASE_DIR / Config.FIREBASE_CREDENTIALS
            if not path.exists():
                raise FileNotFoundError(
                    f"Не найден ключ Firebase: {path}. "
                    "Положите serviceAccountKey.json в папку firebase/ "
                    "и укажите путь в FIREBASE_CREDENTIALS."
                )
            _firebase_app = firebase_admin.initialize_app(
                credentials.Certificate(str(path))
            )
    return _firebase_app


def get_db():
    global _db
    if _db is None:
        _db = firestore.client(app=get_app())
    return _db


def get_auth():
    return auth
