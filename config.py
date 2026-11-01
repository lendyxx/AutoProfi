import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    # Секрет только из окружения. Заглушек и значений по умолчанию нет.
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY")

    FIREBASE_CREDENTIALS = os.getenv(
        "FIREBASE_CREDENTIALS",
        "firebase/serviceAccountKey.json"
    )

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Secure включается только для HTTPS (рабочий контур).
    SESSION_COOKIE_SECURE = os.getenv("FLASK_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = int(
        os.getenv("SESSION_LIFETIME_MINUTES", "480")
    ) * 60
    DEBUG = False


def validate_config():
    if not Config.SECRET_KEY or len(Config.SECRET_KEY) < 32:
        raise RuntimeError(
            "FLASK_SECRET_KEY отсутствует или короче 32 символов. "
            "Сгенерируйте ключ: python -c \"import secrets; print(secrets.token_urlsafe(48))\" "
            "и укажите его в .env (см. .env.example)."
        )
