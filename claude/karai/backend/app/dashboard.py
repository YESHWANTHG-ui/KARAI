"""Local KARAI dashboard, authentication API, and transaction endpoints."""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date
from decimal import Decimal
from functools import partial
from http.cookies import CookieError, SimpleCookie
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
SESSION_COOKIE = "karai_session"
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

    def _cookie_token(self) -> str | None:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else None

    def _current_user(self) -> dict[str, Any]:
        user = self.store.session_user(self._cookie_token())
        if user is None:
            raise APIError(401, "Please sign in to continue.")
        return user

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
                user = self.store.session_user(self._cookie_token())
                self._send_json(200, {
                    "authenticated": user is not None,
                    "setupRequired": self.store.user_count() == 0,
                    "user": user,
                })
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
                user = self._current_user()
                self._require_view(user, "users")
                self._send_json(200, {"users": self.store.list_users()})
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
        try:
            body = self._read_json()
            if route == "/api/setup":
                self.store.setup_owner(
                    str(body.get("username", "")),
                    str(body.get("displayName", "")),
                    str(body.get("password", "")),
                    sample_data=body.get("sampleData") is True,
                )
                token, user = self.store.login(
                    str(body.get("username", "")), str(body.get("password", ""))
                )
                self._send_json(201, {"user": user}, (self._session_cookie(token),))
                return
            if route == "/api/login":
                token, user = self.store.login(
                    str(body.get("username", "")), str(body.get("password", ""))
                )
                self._send_json(200, {"user": user}, (self._session_cookie(token),))
                return
            if route == "/api/logout":
                self.store.logout(self._cookie_token())
                self._send_json(200, {"status": "ok"}, (self._clear_cookie(),))
                return

            user = self._current_user()
            if route == "/api/users":
                self._require_action(user, "users")
                created = self.store.create_user(
                    user,
                    str(body.get("username", "")),
                    str(body.get("displayName", "")),
                    str(body.get("password", "")),
                    str(body.get("role", "")),
                )
                self._send_json(201, {"user": created})
                return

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

    @staticmethod
    def _session_cookie(token: str) -> str:
        return f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200"

    @staticmethod
    def _clear_cookie() -> str:
        return f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local KARAI dashboard.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    args = parser.parse_args()
    store = DashboardStore(args.database)
    server = ThreadingHTTPServer(
        (args.host, args.port), partial(DashboardHandler, store=store)
    )
    print(f"KARAI dashboard running at http://{args.host}:{args.port}")
    if store.user_count() == 0:
        print("First visit: create the workspace owner account in the browser.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nKARAI dashboard stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
