"""Минимальная in-memory замена Firestore для unit-тестов. В рабочую базу не пишет."""

import uuid


class Snapshot:
    def __init__(self, doc_id, data):
        self.id = doc_id
        self._data = dict(data) if data is not None else None

    @property
    def exists(self):
        return self._data is not None

    def to_dict(self):
        return dict(self._data) if self._data is not None else None


class Document:
    def __init__(self, db, path, doc_id):
        self.db = db
        self.path = path
        self.id = str(doc_id)

    def get(self, transaction=None):
        return Snapshot(self.id, self.db.tables.get(self.path, {}).get(self.id))

    def set(self, data, merge=False):
        store = self.db.tables.setdefault(self.path, {})
        if merge and self.id in store:
            store[self.id].update(data)
        else:
            store[self.id] = dict(data)

    def update(self, data):
        store = self.db.tables.setdefault(self.path, {})
        if self.id not in store:
            raise KeyError(f"Документ {self.path}/{self.id} не найден")
        store[self.id].update(data)

    def delete(self):
        self.db.tables.get(self.path, {}).pop(self.id, None)

    def collection(self, name):
        return Collection(self.db, f"{self.path}/{self.id}/{name}")


class Collection:
    def __init__(self, db, name):
        self.db = db
        self.name = name

    def document(self, doc_id=None):
        return Document(self.db, self.name, doc_id or uuid.uuid4().hex[:20])

    def stream(self):
        for doc_id, data in self.db.tables.get(self.name, {}).items():
            yield Snapshot(doc_id, data)

    def limit(self, count):
        docs = list(self.stream())
        return docs[:count]


class FakeDB:
    """Сам выступает транзакцией: реальная атомарность проверяется на настоящем Firestore."""
    def __init__(self):
        self.tables = {}
        self._read_only = False
        self._max_attempts = 1

    def _commit(self):
        pass

    def _rollback(self):
        pass

    def _clean_up(self):
        pass

    def _begin(self, retry_id=None):
        pass

    def update(self, ref, data):
        ref.update(data)

    def set(self, ref, data):
        ref.set(data)

    def collection(self, name):
        return Collection(self, name)

    def transaction(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeAuth:
    def __init__(self):
        self.users = {}
        self.disabled = set()
        self.tokens = {}

    def get_user(self, uid, app=None):
        return SimpleNamespace(uid=uid, email=self.users.get(uid, ""),
                               display_name="Тест", disabled=uid in self.disabled)

    def get_user_by_email(self, email, app=None):
        for uid, value in self.users.items():
            if value == email:
                return self.get_user(uid)
        raise KeyError(email)

    def update_user(self, uid, disabled=None, app=None):
        if disabled:
            self.disabled.add(uid)
        else:
            self.disabled.discard(uid)

    def verify_id_token(self, token, app=None, clock_skew_seconds=0):
        if token not in self.tokens:
            raise ValueError("Неверный токен")
        return {"uid": self.tokens[token], "email": self.users[self.tokens[token]]}


class SimpleNamespace:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
