import importlib.util
import os
import sys
import unittest.mock
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ["FLASK_SECRET_KEY"] = "pytest-secret-key-" + "x" * 40
os.environ["FLASK_COOKIE_SECURE"] = "0"
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location("autoprofi_pytest_app", ROOT / "app.py")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)

from app import firebase, repository  # noqa: E402
from tests.fakes import FakeAuth, FakeDB  # noqa: E402


class Env:
    def __init__(self, app, client, db, auth):
        self.app = app
        self.client = client
        self.db = db
        self.auth = auth

    def login(self, uid, role):
        repository.set_doc("users", uid, {
            "uid": uid, "name": f"Тест {role}", "email": f"{role}@test.ru",
            "role": role, "active": True, "created_at": repository.now_iso()
        })
        with self.client.session_transaction() as session:
            session["user_id"] = uid
        return self

    def post(self, path, data=None):
        self.client.get("/")
        with self.client.session_transaction() as session:
            token = session.get("_csrf_token")
        data = dict(data or {})
        data.setdefault("csrf_token", token)
        return self.client.post(path, data=data)


@pytest.fixture
def env(monkeypatch):
    db = FakeDB()
    auth = FakeAuth()
    firebase._db = db
    monkeypatch.setattr(firebase, "get_auth", lambda: auth)

    patcher = unittest.mock.patch.object(
        repository.firestore, "transactional", lambda func: func
    )
    patcher.start()

    app = main.create_app()
    app.config.update(TESTING=True)
    yield Env(app, app.test_client(), db, auth)
    patcher.stop()
