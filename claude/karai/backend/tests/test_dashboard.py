import tempfile
import unittest
from pathlib import Path

from app.dashboard import dashboard_data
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


if __name__ == "__main__":
    unittest.main()
