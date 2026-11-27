import json
import tempfile
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.dashboard import DashboardHandler, dashboard_data
from app.store import DashboardStore


class DashboardData(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = DashboardStore(Path(self.directory.name) / "karai.sqlite")
        self.store.setup_owner("owner", "Factory Owner", "owner-password-2026", sample_data=True)
        token, self.user = self.store.login("owner", "owner-password-2026")
        self.assertTrue(token)
        self.data = dashboard_data(self.store, self.user)

    def tearDown(self):
        self.directory.cleanup()

    def test_dashboard_uses_benchmark_totals(self):
        self.assertEqual(self.data["production"]["totalCostPaise"], 585500)
        self.assertEqual(self.data["invoice"]["totalPaise"], 787500)
        self.assertEqual(self.data["invoice"]["outstandingPaise"], 387500)

    def test_inventory_and_variances_are_serializable(self):
        inventory = {item["name"]: item for item in self.data["inventory"]}
        self.assertEqual(inventory["Murukku 200 g"]["onHand"], "88")
        flags = {v["name"] for v in self.data["production"]["variances"] if v["flagged"]}
        self.assertEqual(flags, {"Cooking oil", "YIELD"})

    def test_shortage_is_not_reported_as_an_invoice(self):
        self.assertEqual(self.data["distributor"]["shortage"], "32")
        self.assertFalse(self.data["distributor"]["invoiced"])

    def test_dashboard_contains_the_authenticated_role(self):
        self.assertEqual(self.data["user"]["role"], "OWNER")
        self.assertIn("finance", self.data["permissions"]["views"])


class DashboardHTTP(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = DashboardStore(Path(self.directory.name) / "karai.sqlite")
        self.store.setup_owner("owner", "Factory Owner", "owner-password-2026", sample_data=True)
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(DashboardHandler, store=self.store)
        )
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.directory.cleanup()

    def request(self, path, method="GET", body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        request = Request(
            self.base_url + path, data=data, headers=headers, method=method
        )
        try:
            with urlopen(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_dashboard_and_entries_work_without_sign_in(self):
        status, session = self.request("/api/session")
        self.assertEqual(status, 200)
        self.assertEqual(session["mode"], "local")
        self.assertNotIn("authenticated", session)

        status, snapshot = self.request("/api/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(snapshot["user"]["displayName"], "Local operator")
        self.assertTrue(snapshot["sampleData"])

        status, _ = self.request(
            "/api/transactions/receipts",
            "POST",
            {"entryType": "opening", "item": "Flour", "quantity": "10", "unitCost": "42"},
        )
        self.assertEqual(status, 201)

    def test_sign_in_and_user_routes_are_disabled(self):
        self.assertEqual(
            self.request("/api/login", "POST", {"username": "owner", "password": "x"})[0],
            404,
        )
        self.assertEqual(
            self.request("/api/setup", "POST", {"username": "new", "password": "x"})[0],
            404,
        )
        self.assertEqual(self.request("/api/users")[0], 404)


if __name__ == "__main__":
    unittest.main()
