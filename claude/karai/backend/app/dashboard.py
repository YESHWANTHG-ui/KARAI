"""Local KARAI dashboard, authentication API, and transaction endpoints."""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date
from decimal import Decimal
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from app.core.ledger import InsufficientStock
from app.core.money import D
from app.core.receivables import ageing
from app.store import (
    ACTION_PERMISSIONS,
    ITEM_META,
    VIEW_PERMISSIONS,
    APIError,
    DashboardStore,
)


ROOT = Path(__file__).resolve().parents[2]
WEB_ROOT = ROOT / "frontend"
DATABASE_PATH = ROOT / "backend" / "karai.sqlite"
MAX_REQUEST_BYTES = 64 * 1024


def _number(value: Any) -> str:
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def _invoice_data(invoice: Any) -> dict[str, Any]:
    return {
        "number": invoice.number,
        "date": invoice.date.isoformat(),
        "customer": invoice.customer,
        "state": invoice.customer_state,
        "status": "DISPATCHED",
        "taxablePaise": invoice.taxable,
        "cgstPaise": invoice.cgst,
        "sgstPaise": invoice.sgst,
        "igstPaise": invoice.igst,
        "totalPaise": invoice.total,
        "paidPaise": invoice.paid,
        "outstandingPaise": invoice.outstanding,
        "payments": [
            {"reference": reference, "amountPaise": amount}
            for reference, amount in invoice.payments
        ],
    }


def dashboard_data(store: DashboardStore, user: dict[str, Any]) -> dict[str, Any]:
    state = store.state()
    ledger = state["ledger"]
    invoices = [_invoice_data(invoice) for invoice in state["invoices"]]
    latest_invoice = invoices[-1] if invoices else {
        "number": "",
        "date": date.today().isoformat(),
        "customer": "",
        "state": "",
        "status": "NONE",
        "taxablePaise": 0,
        "cgstPaise": 0,
        "sgstPaise": 0,
        "igstPaise": 0,
        "totalPaise": 0,
        "paidPaise": 0,
        "outstandingPaise": 0,
        "payments": [],
    }
    production_run = state["productions"][-1] if state["productions"] else None
    production_date = state["productionDates"][-1] if state["productionDates"] else date.today()
    inventory = []

    for item, (category, unit) in ITEM_META.items():
        summary = ledger.summary(item)
        inventory.append({
            "name": item,
            "category": category,
            "unit": unit,
            "onHand": _number(summary["closing"]),
            "opening": _number(summary["opening"]),
            "receipts": _number(summary["receipts"]),
            "issued": _number(summary["issues"]),
            "damaged": _number(summary["damage"]),
            "sold": _number(summary["sales"]),
            "valuePaise": int(summary["value_paise"]),
            "unitCostPaise": int(ledger.avg_cost(item)),
        })

    activity = [{
        "sequence": movement.seq,
        "item": movement.item,
        "kind": movement.kind.value,
        "quantity": _number(movement.qty_delta),
        "balance": _number(movement.qty_after),
        "source": movement.source_id,
        "note": movement.note,
    } for movement in ledger.movements[-100:]]

    production = {
        "runId": production_run.run_id if production_run else "—",
        "product": production_run.product if production_run else "Murukku 200 g",
        "date": production_date.isoformat(),
        "goodOutput": _number(production_run.good_output) if production_run else "0",
        "expectedOutput": _number(production_run.expected_output) if production_run else "0",
        "materialCostPaise": production_run.consumption_cost_paise if production_run else 0,
        "labourPaise": production_run.labour_paise if production_run else 0,
        "utilitiesPaise": production_run.gas_power_paise if production_run else 0,
        "totalCostPaise": production_run.total_cost_paise if production_run else 0,
        "costPerPacketPaise": int(production_run.cost_per_good_packet_paise) if production_run else 0,
        "variances": [{
            "name": variance.name,
            "planned": _number(variance.planned),
            "actual": _number(variance.actual),
            "percent": _number(variance.pct),
            "flagged": variance.flagged,
            "category": variance.category,
        } for variance in production_run.variances] if production_run else [],
    }
    revenue_paise = sum(invoice["totalPaise"] for invoice in invoices)
    collected_paise = sum(invoice["paidPaise"] for invoice in invoices)
    receivable_paise = sum(invoice["outstandingPaise"] for invoice in invoices)
    inventory_value_paise = sum(item["valuePaise"] for item in inventory)
    finished_quantity = ledger.on_hand("Murukku 200 g")
    requested_quantity = D(120)

    return {
        "asOf": date.today().isoformat(),
        "user": user,
        "permissions": {
            "views": list(VIEW_PERMISSIONS[user["role"]]),
            "actions": list(ACTION_PERMISSIONS[user["role"]]),
        },
        "summary": {
            "revenuePaise": revenue_paise,
            "collectedPaise": collected_paise,
            "receivablePaise": receivable_paise,
            "inventoryValuePaise": inventory_value_paise,
            "invoiceCount": len(invoices),
            "inventoryCount": len(inventory),
        },
        "production": production,
        "productions": [{
            "runId": item.run_id,
            "product": item.product,
            "goodOutput": _number(item.good_output),
            "expectedOutput": _number(item.expected_output),
            "totalCostPaise": item.total_cost_paise,
            "date": day.isoformat(),
        } for item, day in zip(state["productions"], state["productionDates"])],
        "invoice": latest_invoice,
        "invoices": invoices,
        "ageing": ageing(state["invoices"], date.today()),
        "distributor": {
            "name": "Availability preview",
            "requested": _number(requested_quantity),
            "available": _number(finished_quantity),
            "shortage": _number(max(requested_quantity - finished_quantity, D(0))),
            "invoiced": False,
            "invoiced": False,
        },
        "inventory": inventory,
        "activity": activity,
        "sampleData": state["sampleData"],
    }


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(
        self,
        *args: Any,
        store: DashboardStore,
        **kwargs: Any,
    ) -> None:
        self.store = store
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def _send_json(
        self, status: int, payload: dict[str, Any], headers: tuple[str, ...] = ()
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for header in headers:
            self.send_header("Set-Cookie", header)
        self.end_headers()
        self.wfile.write(body)

    def _current_user(self) -> dict[str, Any]:
        return self.store.local_user()

    def _require_view(self, user: dict[str, Any], view: str) -> None:
        if view not in VIEW_PERMISSIONS[user["role"]]:
            raise APIError(403, "Your account does not have access to this section.")

    def _require_action(self, user: dict[str, Any], action: str) -> None:
        if action not in ACTION_PERMISSIONS[user["role"]]:
            raise APIError(403, "Your account is not permitted to perform this action.")

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise APIError(400, "Invalid request length.") from error
        if length < 1 or length > MAX_REQUEST_BYTES:
            raise APIError(413, "Request body is empty or too large.")
        if "application/json" not in self.headers.get("Content-Type", "").lower():
            raise APIError(415, "Send this request as application/json.")
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise APIError(400, "Request body must be valid JSON.") from error
        if not isinstance(body, dict):
            raise APIError(400, "Request body must be a JSON object.")
        return body

    def do_GET(self) -> None:
        route = urlsplit(self.path).path
        try:
            if route == "/api/session":
                self._send_json(200, {"mode": "local", "user": self.store.local_user()})
                return
            if route == "/api/health":
                self._send_json(200, {"status": "ok"})
                return
            if route == "/api/dashboard":
                user = self._current_user()
                self._require_view(user, "overview")
                self._send_json(200, dashboard_data(self.store, user))
                return
            if route == "/api/users":
                self._send_json(404, {"error": "User accounts are disabled in local mode."})
                return
            if route.startswith("/api/"):
                self._send_json(404, {"error": "API route not found."})
                return
        except APIError as error:
            self._send_json(error.status, {"error": str(error)})
            return
        if route == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        if route in ("/api/setup", "/api/login", "/api/logout", "/api/users"):
            self._send_json(
                404, {"error": "Sign-in and user accounts are disabled in local mode."}
            )
            return
        try:
            body = self._read_json()

            user = self._current_user()

            event_routes = {
                "/api/transactions/receipts": ("receipt", "receipt"),
                "/api/transactions/production": ("production", "production"),
                "/api/transactions/invoices": ("invoice", "invoice"),
                "/api/transactions/payments": ("payment", "payment"),
            }
            if route in event_routes:
                action, kind = event_routes[route]
                self._require_action(user, action)
                result = self.store.append_event(user, kind, body)
                self._send_json(201, result)
                return
            self._send_json(404, {"error": "API route not found."})
        except APIError as error:
            self._send_json(error.status, {"error": str(error)})
        except InsufficientStock as error:
            self._send_json(409, {"error": str(error)})
        except (ValueError, TypeError) as error:
            self._send_json(400, {"error": str(error)})
        except sqlite3.IntegrityError:
            self._send_json(409, {"error": "The transaction conflicts with existing data."})
        except sqlite3.DatabaseError as error:
            self.log_error("Local database operation failed: %s", error)
            self._send_json(500, {"error": "Local storage failed; the entry was not saved."})

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run KARAI locally without sign-in; anyone using this computer can view and edit data."
    )
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    args = parser.parse_args()
    store = DashboardStore(args.database)
    server = ThreadingHTTPServer(
        ("127.0.0.1", args.port), partial(DashboardHandler, store=store)
    )
    print(f"KARAI dashboard running at http://127.0.0.1:{args.port}")
    print("Local no-sign-in mode: anyone using this computer can view and edit workspace data.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nKARAI dashboard stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
