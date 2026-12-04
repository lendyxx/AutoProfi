import importlib.util
import os
import unittest
import unittest.mock
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["FLASK_SECRET_KEY"] = "test-secret-key-" + "x" * 40
os.environ["FLASK_COOKIE_SECURE"] = "0"

spec = importlib.util.spec_from_file_location("autoprofi_main", ROOT / "app.py")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)

from app import firebase, repository, security, validation  # noqa: E402
from tests.fakes import FakeAuth, FakeDB  # noqa: E402


class BaseTest(unittest.TestCase):
    def setUp(self):
        self.db = FakeDB()
        self.auth = FakeAuth()
        firebase._db = self.db
        firebase.get_auth = lambda: self.auth

        # Заглушка не реализует протокол внутренних вызовов SDK; логика транзакций
        # проверяется как последовательность операций, реальная атомарность — на Firestore.
        patcher = unittest.mock.patch.object(
            repository.firestore, "transactional", lambda func: func
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.app = main.create_app()
        self.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
        self.client = self.app.test_client()

    def token(self):
        self.client.get("/", follow_redirects=True)
        with self.client.session_transaction() as session:
            return session.get("_csrf_token")

    def login_as(self, uid, role):
        repository.set_doc("users", uid, {
            "uid": uid, "name": f"Тест {role}", "email": f"{role}@test.ru",
            "phone": "", "role": role, "active": True,
            "created_at": repository.now_iso()
        })
        with self.client.session_transaction() as session:
            session["user_id"] = uid
            session["role"] = role

    def post(self, path, data=None, token=None, follow_redirects=False):
        data = dict(data or {})
        data.setdefault("csrf_token", token or self.token())
        return self.client.post(path, data=data, follow_redirects=follow_redirects)


class SecurityTest(BaseTest):
    def test_roles_and_direct_urls(self):
        cases = [
            ("u1", "user", "/employees/", 403),
            ("u1", "user", "/parts/", 403),
            ("u1", "user", "/reports/", 403),
            ("m1", "mechanic", "/requests/", 200),
            ("m1", "mechanic", "/requests/create", 403),
            ("m1", "mechanic", "/parts/", 403),
            ("s1", "storekeeper", "/parts/", 200),
            ("s1", "storekeeper", "/employees/", 403),
            ("r1", "receptionist", "/employees/", 403),
            ("r1", "receptionist", "/clients/", 200),
            ("a1", "admin", "/reports/", 200),
            ("d1", "director", "/reports/", 200),
        ]
        for uid, role, path, expected in cases:
            with self.subTest(role=role, path=path):
                self.login_as(uid, role)
                self.assertEqual(self.client.get(path).status_code, expected)
                with self.client.session_transaction() as session:
                    session.clear()

    def test_anonymous_redirect_and_forged_session_role(self):
        self.assertEqual(self.client.get("/requests/").status_code, 302)
        repository.set_doc("users", "u1", {
            "name": "Обычный", "email": "u@test.ru", "role": "user", "active": True
        })
        with self.client.session_transaction() as session:
            session["user_id"] = "u1"
            session["role"] = "admin"
        self.assertEqual(self.client.get("/employees/").status_code, 403)

    def test_blocked_user_loses_access_immediately(self):
        self.login_as("u1", "receptionist")
        repository.update_doc("users", "u1", {"active": False})
        self.assertEqual(self.client.get("/requests/").status_code, 302)

    def test_csrf_required(self):
        self.login_as("a1", "admin")
        response = self.client.post("/clients/create", data={
            "name": "Тест", "phone": "+70000000000"
        })
        self.assertEqual(response.status_code, 400)
        response = self.post("/clients/create", {"name": "Тест", "phone": "+70000000000"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(list(repository.docs("clients"))), 1)

    def test_last_admin_protection(self):
        self.login_as("a1", "admin")
        response = self.post(f"/employees/a1/status", {"active": "0"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(repository.get_doc("users", "a1")["active"])


class RegistrationTest(BaseTest):
    def test_registration_forces_user_role(self):
        self.auth.users["new"] = "new@test.ru"
        self.auth.tokens["token"] = "new"
        response = self.client.post(
            "/auth/register",
            json={"role": "admin"},
            headers={"Authorization": "Bearer token", "X-CSRF-Token": self.token()}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(repository.get_doc("users", "new")["role"], "user")

    def test_blocked_user_cannot_create_session(self):
        self.auth.users["new"] = "new@test.ru"
        self.auth.tokens["token"] = "new"
        repository.set_doc("users", "new", {
            "name": "Тест", "email": "new@test.ru", "role": "admin", "active": False
        })
        response = self.client.post(
            "/auth/session",
            headers={"Authorization": "Bearer token", "X-CSRF-Token": self.token()}
        )
        self.assertEqual(response.status_code, 403)


class ValidationTest(unittest.TestCase):
    def test_vin_and_year(self):
        self.assertEqual(validation.validate_vin("jtnb11hk303012345"), "JTNB11HK303012345")
        with self.assertRaises(ValueError):
            validation.validate_vin("JTNB11HK30301234I")
        with self.assertRaises(ValueError):
            validation.validate_vin("123")
        self.assertEqual(validation.validate_year("2027"), 2027)
        with self.assertRaises(ValueError):
            validation.validate_year("1899")

    def test_money_and_csv(self):
        self.assertEqual(validation.parse_money("1234,56"), Decimal("1234.56"))
        with self.assertRaises(ValueError):
            validation.parse_money("-1")
        self.assertEqual(validation.safe_csv("=1+1"), "'=1+1")
        self.assertEqual(validation.safe_csv("Обычный"), "Обычный")


class RequestFlowTest(BaseTest):
    def setUp(self):
        super().setUp()
        self.login_as("a1", "admin")
        repository.create_doc("clients", {"name": "Клиент", "phone": "+79990000000"})
        self.client_id = list(repository.docs("clients"))[0]["id"]
        repository.create_doc("vehicles", {
            "client_id": self.client_id, "brand": "Toyota", "model": "Camry",
            "year": 2020, "plate": "А123АА39", "vin": "JTNB11HK303012345"
        })
        self.vehicle_id = list(repository.docs("vehicles"))[0]["id"]
        repository.set_doc("users", "m1", {
            "name": "Механик", "email": "m@test.ru", "role": "mechanic", "active": True
        })
        repository.create_doc("work_catalog", {
            "name": "Замена масла", "category": "Двигатель", "description": "Работа",
            "price": "1500.00", "duration": 1.0
        })
        self.work_id = list(repository.docs("work_catalog"))[0]["id"]
        repository.create_doc("parts", {
            "name": "Фильтр", "article": "OF-1", "category": "Фильтры",
            "quantity": 5, "min_quantity": 1,
            "purchase_price": "450.00", "sale_price": "750.50"
        })
        self.part_id = list(repository.docs("parts"))[0]["id"]

    def create_request(self):
        response = self.post("/requests/create", {
            "client_id": self.client_id, "vehicle_id": self.vehicle_id,
            "assignee_id": "m1", "problem": "Шум в двигателе"
        })
        self.assertEqual(response.status_code, 302)
        return list(repository.docs("requests"))[0]["id"]

    def test_create_link_add_items_and_total(self):
        request_id = self.create_request()
        item = repository.get_doc("requests", request_id)
        self.assertEqual(item["client_id"], self.client_id)
        self.assertEqual(item["vehicle_id"], self.vehicle_id)

        self.post(f"/requests/{request_id}/work", {"work_id": self.work_id, "quantity": "2"})
        self.post(f"/requests/{request_id}/part", {"part_id": self.part_id, "quantity": "3"})
        item = repository.get_doc("requests", request_id)
        self.assertEqual(item["total"], "5251.50")
        # До согласования склад не меняется.
        self.assertEqual(repository.get_doc("parts", self.part_id)["quantity"], 5)
        self.assertEqual(list(repository.docs("stock_movements")), [])

        for status in ("На диагностике", "Ожидает согласования", "Согласована"):
            self.post(f"/requests/{request_id}/update", {"status": status})
        part = repository.get_doc("parts", self.part_id)
        self.assertEqual(part["reserved"], 3)
        self.assertEqual(part["quantity"], 5)
        movements = list(repository.docs("stock_movements"))
        self.assertEqual(len(movements), 1)
        self.assertEqual(movements[0]["type"], "Резерв")

        response = self.post(f"/requests/{request_id}/part", {"part_id": self.part_id, "quantity": "10"})
        self.assertEqual(response.status_code, 302)
        item = repository.get_doc("requests", request_id)
        self.assertEqual(item["status"], "Ожидает согласования")
        self.assertEqual(repository.get_doc("parts", self.part_id)["reserved"], 0)
        self.assertIn("composition_changed", [event["event"] for event in item["history"]])
        changed = [event for event in item["history"] if event["event"] == "composition_changed"][-1]
        self.assertEqual(changed["old_total"], "5251.50")

    def test_status_transitions(self):
        request_id = self.create_request()
        self.post(f"/requests/{request_id}/update", {"status": "В работе"})
        self.assertEqual(repository.get_doc("requests", request_id)["status"], "Новая")

        self.post(f"/requests/{request_id}/update", {"status": "На диагностике"})
        self.assertEqual(repository.get_doc("requests", request_id)["status"], "На диагностике")
        self.assertEqual(len(repository.get_doc("requests", request_id)["history"]), 2)

    def test_mechanic_cannot_do_receptionist_work(self):
        request_id = self.create_request()
        with self.client.session_transaction() as session:
            session["user_id"] = "m1"
            session["role"] = "mechanic"
        self.post(f"/requests/{request_id}/update", {"status": "На диагностике"})
        self.assertEqual(repository.get_doc("requests", request_id)["status"], "Новая")
        self.assertEqual(self.client.get("/requests/create").status_code, 403)


class StockTest(BaseTest):
    def setUp(self):
        super().setUp()
        self.login_as("s1", "storekeeper")
        repository.create_doc("parts", {
            "name": "Фильтр", "article": "OF-1", "category": "Фильтры",
            "quantity": 2, "min_quantity": 1,
            "purchase_price": "100.00", "sale_price": "200.00"
        })
        self.part_id = list(repository.docs("parts"))[0]["id"]

    def test_movements_persist_and_check_stock(self):
        self.post(f"/parts/{self.part_id}/movement", {
            "type": "Поступление", "quantity": "3", "comment": "Поставка"
        })
        self.assertEqual(repository.get_doc("parts", self.part_id)["quantity"], 5)
        self.post(f"/parts/{self.part_id}/movement", {
            "type": "Списание", "quantity": "10", "comment": "Ошибка"
        })
        self.assertEqual(repository.get_doc("parts", self.part_id)["quantity"], 5)
        self.assertEqual(len(list(repository.docs("stock_movements"))), 1)


class ReportTest(BaseTest):
    def test_reports_use_real_data(self):
        self.login_as("a1", "admin")
        repository.create_doc("requests", {
            "client_id": "c1", "vehicle_id": "v1", "status": "Выдано",
            "works": [{"name": "Замена масла", "quantity": 2, "amount": "3000.00"}],
            "parts": [], "total": "3000.00", "created_at": "2026-01-15T10:00:00+00:00"
        })
        repository.create_doc("payments", {
            "request_id": list(repository.docs("requests"))[0]["id"],
            "amount": "3000.00", "method": "Карта",
            "paid_at": repository.now_iso()
        })
        response = self.client.get("/reports/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("3 000.00".encode(), response.data)
        self.assertIn(b"\xd0\x97\xd0\xb0\xd0\xbc\xd0\xb5\xd0\xbd\xd0\xb0", response.data)

        response = self.client.get("/reports/export?date_from=2026-02-01")
        text = response.data.decode("utf-8-sig")
        self.assertTrue(text.startswith("Номер заявки"))
        self.assertNotIn("Замена масла", text)


class PolishTest(BaseTest):
    def test_custom_404_and_no_cache(self):
        response = self.client.get("/no-such-page")
        self.assertEqual(response.status_code, 404)
        self.assertIn(b"404", response.data)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertIn(b"favicon.svg", self.client.get("/auth/login").data)

    def test_pagination(self):
        self.login_as("a1", "admin")
        for index in range(15):
            repository.create_doc("clients", {
                "name": f"Клиент {index}", "phone": "+70000000000"
            })
        first = self.client.get("/clients/")
        self.assertEqual(first.status_code, 200)
        self.assertIn(b"?page=2", first.data)
        self.assertNotIn(b"page=3", first.data)
        second = self.client.get("/clients/?page=2")
        self.assertEqual(second.status_code, 200)
        self.assertIn(b"?page=1", second.data)

    def test_empty_states_render(self):
        self.login_as("a1", "admin")
        for path in ("/requests/", "/clients/", "/parts/", "/reports/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"empty-state", response.data)

    def test_monospace_and_numeric_classes(self):
        self.login_as("a1", "admin")
        repository.create_doc("clients", {"name": "Клиент", "phone": "+70000000000"})
        response = self.client.get("/clients/")
        self.assertIn(b'class="mono tabular"', response.data)

    def test_mobile_drawer_markup(self):
        self.login_as("a1", "admin")
        response = self.client.get("/")
        self.assertIn(b"sidebar-toggle", response.data)
        self.assertIn(b"sidebar-backdrop", response.data)
        self.assertIn(b"sidebar-open", response.data)

    def test_flash_renders_as_toast(self):
        self.login_as("a1", "admin")
        response = self.post("/clients/create", {
            "name": "Тест", "phone": "+70000000000"
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"toast-item", response.data)

    def test_part_creation_writes_movement(self):
        self.login_as("s1", "storekeeper")
        response = self.post("/parts/create", {
            "name": "Тестовая деталь", "article": "TT-1", "category": "Другое",
            "quantity": "4", "min_quantity": "1",
            "purchase_price": "100.00", "sale_price": "200.00"
        })
        self.assertEqual(response.status_code, 302)
        part = list(repository.docs("parts"))[0]
        movements = list(repository.docs("stock_movements"))
        self.assertEqual(part["quantity"], 4)
        self.assertEqual(len(movements), 1)
        self.assertEqual(movements[0]["type"], "Поступление")


if __name__ == "__main__":
    unittest.main()
