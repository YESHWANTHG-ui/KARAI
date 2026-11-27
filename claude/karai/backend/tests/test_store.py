import tempfile
import unittest
from pathlib import Path

from app.dashboard import dashboard_data
from app.store import APIError, DashboardStore
from app.core.ledger import InsufficientStock


PASSWORD = "owner-password-2026"


class DashboardStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "karai.sqlite"
        self.store = DashboardStore(self.path)
        self.store.setup_owner("owner", "Factory Owner", PASSWORD)
        _, self.owner = self.store.login("owner", PASSWORD)

    def tearDown(self):
        self.directory.cleanup()

    def test_role_accounts_are_separate_and_password_checked(self):
        user = self.store.create_user(
            self.owner, "floor", "Floor Operator", "floor-password-2026", "PRODUCTION"
        )
        self.assertEqual(user["role"], "PRODUCTION")
        self.assertNotIn("finance", user["views"])
        with self.assertRaises(APIError):
            self.store.login("floor", "wrong-password-2026")
        _, signed_in = self.store.login("floor", "floor-password-2026")
        self.assertEqual(signed_in["username"], "floor")

    def test_dotted_username_is_accepted_and_trimmed(self):
        created = self.store.create_user(
            self.owner,
            "  yeshwanth.g  ",
            "Yeshwanth G",
            "yeshwanth-password-2026",
            "SALESMAN",
        )
        self.assertEqual(created["username"], "yeshwanth.g")
        _, signed_in = self.store.login("yeshwanth.g", "yeshwanth-password-2026")
        self.assertEqual(signed_in["username"], "yeshwanth.g")

    def test_local_user_uses_generic_identity_and_is_created_when_missing(self):
        empty_store = DashboardStore(Path(self.directory.name) / "empty.sqlite")

        first = empty_store.local_user()
        second = empty_store.local_user()

        self.assertEqual(first["displayName"], "Local operator")
        self.assertEqual(first["role"], "OWNER")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(empty_store.user_count(), 1)

    def test_receipt_persists_and_failed_production_is_atomic(self):
        self.store.append_event(self.owner, "receipt", {
            "entryType": "opening",
            "item": "Flour",
            "quantity": "100",
            "unitCost": "42",
        })
        before = self.store.state()["ledger"].on_hand("Flour")
        event_count = len(self.store.events())
        with self.assertRaises(InsufficientStock):
            self.store.append_event(self.owner, "production", {
                "batches": "1",
                "goodOutput": "180",
                "date": "2026-11-27",
                "labour": "100",
                "utilities": "50",
                "damagedPouches": "0",
                "consumed": {
                    "Flour": "40",
                    "Cooking oil": "10",
                    "Salt and spice mix": "1.2",
                    "200 g pouch": "200",
                    "Carton": "10",
                },
            })
        restarted_store = DashboardStore(self.path)
        self.assertEqual(restarted_store.state()["ledger"].on_hand("Flour"), before)
        self.assertEqual(len(restarted_store.events()), event_count)

    def test_invoice_and_payment_update_finance_summary(self):
        self.store.append_event(self.owner, "receipt", {
            "entryType": "opening",
            "item": "Murukku 200 g",
            "quantity": "8",
            "unitCost": "30",
        })
        created = self.store.append_event(self.owner, "invoice", {
            "customer": "Shop One",
            "state": "Tamil Nadu",
            "quantity": "2",
            "unitPrice": "50",
            "date": "2026-11-27",
        })
        invoice_number = created["invoiceNumber"]
        self.store.append_event(self.owner, "payment", {
            "invoiceNumber": invoice_number,
            "amount": "20",
            "reference": "RCPT-001",
        })
        saved = DashboardStore(self.path)
        data = dashboard_data(saved, self.owner)
        self.assertEqual(data["summary"]["revenuePaise"], 10500)
        self.assertEqual(data["summary"]["collectedPaise"], 2000)
        self.assertEqual(data["summary"]["receivablePaise"], 8500)

    def test_fresh_workspace_starts_empty(self):
        _, user = self.store.login("owner", PASSWORD)
        data = dashboard_data(self.store, user)
        self.assertEqual(data["summary"]["invoiceCount"], 0)
        self.assertEqual(data["summary"]["inventoryValuePaise"], 0)
        self.assertEqual(data["productions"], [])


if __name__ == "__main__":
    unittest.main()
