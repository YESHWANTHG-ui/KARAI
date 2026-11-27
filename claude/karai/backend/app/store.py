"""SQLite-backed users, sessions, and replayable business transactions."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import uuid
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any, Generator

from app.core.benchmark import BOM, FG, run_benchmark
from app.core.gst import InvoiceNumberer
from app.core.ledger import Kind, StockLedger
from app.core.money import D, to_paise
from app.core.production import add_conversion_costs, run_production
from app.core.receivables import record_payment
from app.core.sales import approve_and_invoice, dispatch


ITEM_META = {
    "Flour": ("raw", "kg"),
    "Cooking oil": ("raw", "L"),
    "Salt and spice mix": ("raw", "kg"),
    "200 g pouch": ("packaging", "pcs"),
    "Carton": ("packaging", "pcs"),
    FG: ("finished", "packs"),
}
ROLES = ("OWNER", "ADMIN", "PRODUCTION", "SALESMAN", "AUDITOR")
VIEW_PERMISSIONS = {
    "OWNER": ("overview", "production", "inventory", "finance", "audit", "users"),
    "ADMIN": ("overview", "production", "inventory", "finance", "audit", "users"),
    "PRODUCTION": ("overview", "production", "inventory", "audit"),
    "SALESMAN": ("overview", "finance"),
    "AUDITOR": ("overview", "production", "inventory", "finance", "audit"),
}
ACTION_PERMISSIONS = {
    "OWNER": ("receipt", "production", "invoice", "payment", "users"),
    "ADMIN": ("receipt", "production", "invoice", "payment", "users"),
    "PRODUCTION": ("receipt", "production"),
    "SALESMAN": ("invoice", "payment"),
    "AUDITOR": (),
}
PASSWORD_ITERATIONS = 310_000
SESSION_HOURS = 12


class APIError(Exception):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


class DashboardStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    kind TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            connection.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('sample_data', '0')"
            )

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def _write(self) -> Generator[sqlite3.Connection, None, None]:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(microsecond=0)

    @staticmethod
    def _validate_user(username: str, display_name: str, password: str) -> None:
        if not re.fullmatch(r"[a-zA-Z0-9._-]{3,32}", username):
            raise APIError(400, "Use 3–32 characters: letters, numbers, period, dash, or underscore. No spaces.")
        if not 2 <= len(display_name.strip()) <= 80:
            raise APIError(400, "Display name must be between 2 and 80 characters.")
        if len(password) < 10:
            raise APIError(400, "Password must be at least 10 characters.")
        if len(password) > 256:
            raise APIError(400, "Password is too long.")

    @staticmethod
    def _normalize_username(username: str) -> str:
        return unicodedata.normalize("NFKC", username).strip()

    @staticmethod
    def _password_hash(password: str, salt: bytes) -> str:
        return hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
        ).hex()

    @classmethod
    def _insert_user(
        cls,
        connection: sqlite3.Connection,
        username: str,
        display_name: str,
        password: str,
        role: str,
    ) -> int:
        username = cls._normalize_username(username)
        display_name = display_name.strip()
        cls._validate_user(username, display_name, password)
        if role not in ROLES:
            raise APIError(400, "Choose one of the available roles.")
        salt = secrets.token_bytes(16)
        cursor = connection.execute(
            """
            INSERT INTO users (username, display_name, role, salt, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                display_name,
                role,
                salt.hex(),
                cls._password_hash(password, salt),
                cls._now().isoformat(),
            ),
        )
        return int(cursor.lastrowid)

    def setup_owner(
        self, username: str, display_name: str, password: str, sample_data: bool = False
    ) -> None:
        with self._write() as connection:
            if connection.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise APIError(409, "Workspace setup is already complete. Please sign in.")
            self._insert_user(connection, username, display_name, password, "OWNER")
            connection.execute(
                "UPDATE settings SET value = ? WHERE key = 'sample_data'",
                ("1" if sample_data else "0",),
            )

    def local_user(self) -> dict[str, Any]:
        with self._write() as connection:
            row = connection.execute(
                """
                SELECT id, username, display_name, role, created_at
                FROM users WHERE role = 'OWNER' ORDER BY id LIMIT 1
                """
            ).fetchone()
            if row is None:
                user_id = self._insert_user(
                    connection,
                    f"local-{secrets.token_hex(6)}",
                    "Local operator",
                    secrets.token_urlsafe(32),
                    "OWNER",
                )
                row = connection.execute(
                    """
                    SELECT id, username, display_name, role, created_at
                    FROM users WHERE id = ?
                    """,
                    (user_id,),
                ).fetchone()
            user = self._public_user(row)
            user["username"] = "local"
            user["displayName"] = "Local operator"
            return user

    def create_user(
        self,
        actor: dict[str, Any],
        username: str,
        display_name: str,
        password: str,
        role: str,
    ) -> dict[str, Any]:
        if actor["role"] not in ("OWNER", "ADMIN"):
            raise APIError(403, "Only an owner or admin can add users.")
        if actor["role"] == "ADMIN" and role == "OWNER":
            raise APIError(403, "Admins cannot create owner accounts.")
        with self._write() as connection:
            try:
                user_id = self._insert_user(
                    connection, username, display_name, password, role
                )
            except sqlite3.IntegrityError as error:
                raise APIError(409, "That username is already in use.") from error
            row = connection.execute(
                "SELECT id, username, display_name, role, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            return self._public_user(row)

    @staticmethod
    def _public_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "username": row["username"],
            "displayName": row["display_name"],
            "role": row["role"],
            "createdAt": row["created_at"],
            "views": list(VIEW_PERMISSIONS[row["role"]]),
            "actions": list(ACTION_PERMISSIONS[row["role"]]),
        }

    def list_users(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, username, display_name, role, created_at FROM users ORDER BY id"
            ).fetchall()
            return [self._public_user(row) for row in rows]

    def user_count(self) -> int:
        with self._connection() as connection:
            return int(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    def login(self, username: str, password: str) -> tuple[str, dict[str, Any]]:
        with self._write() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
                (self._normalize_username(username),),
            ).fetchone()
            if row is None:
                self._password_hash(password, bytes(16))
                raise APIError(401, "Username or password is incorrect.")
            candidate = self._password_hash(password, bytes.fromhex(row["salt"]))
            if not hmac.compare_digest(candidate, row["password_hash"]):
                raise APIError(401, "Username or password is incorrect.")
            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
            now = self._now()
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now.isoformat(),))
            connection.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (
                    token_hash,
                    row["id"],
                    (now + timedelta(hours=SESSION_HOURS)).isoformat(),
                ),
            )
            return token, self._public_user(row)

    def session_user(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        token_hash = hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT users.id, users.username, users.display_name, users.role, users.created_at
                FROM sessions JOIN users ON users.id = sessions.user_id
                WHERE sessions.token_hash = ? AND sessions.expires_at > ?
                """,
                (token_hash, self._now().isoformat()),
            ).fetchone()
            return self._public_user(row) if row else None

    def logout(self, token: str | None) -> None:
        if not token:
            return
        token_hash = hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()
        with self._write() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def events(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT event_id, kind, payload FROM events ORDER BY id"
            ).fetchall()
            return [{
                "id": row["event_id"],
                "kind": row["kind"],
                "payload": json.loads(row["payload"]),
            } for row in rows]

    def state(self) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT value FROM settings WHERE key = 'sample_data'"
            ).fetchone()
            sample_data = row is not None and row["value"] == "1"
            rows = connection.execute(
                "SELECT event_id, kind, payload FROM events ORDER BY id"
            ).fetchall()
        events = [{
            "id": item["event_id"],
            "kind": item["kind"],
            "payload": json.loads(item["payload"]),
        } for item in rows]
        return _build_state(events, sample_data)

    def append_event(
        self, actor: dict[str, Any], kind: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        with self._write() as connection:
            rows = connection.execute(
                "SELECT event_id, kind, payload FROM events ORDER BY id"
            ).fetchall()
            events = [{
                "id": row["event_id"],
                "kind": row["kind"],
                "payload": json.loads(row["payload"]),
            } for row in rows]
            setting = connection.execute(
                "SELECT value FROM settings WHERE key = 'sample_data'"
            ).fetchone()
            event = {"id": uuid.uuid4().hex[:12].upper(), "kind": kind, "payload": payload}
            sample_data = setting is not None and setting["value"] == "1"
            state = _build_state(events, sample_data)
            outcome = _apply_event(state, event)
            connection.execute(
                """
                INSERT INTO events (event_id, kind, payload, user_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    event["id"],
                    kind,
                    json.dumps(payload, ensure_ascii=False),
                    actor["id"],
                    self._now().isoformat(),
                ),
            )
            return {"eventId": event["id"], **outcome}


def _quantity(value: Any, label: str, allow_zero: bool = False) -> Decimal:
    try:
        number = D(str(value))
    except (DecimalException, TypeError, ValueError) as error:
        raise APIError(400, f"{label} must be a valid number.") from error
    if not number.is_finite() or number < 0 or (not allow_zero and number == 0):
        requirement = "zero or greater" if allow_zero else "greater than zero"
        raise APIError(400, f"{label} must be {requirement}.")
    return number


def _required_text(value: Any, label: str, max_length: int = 100) -> str:
    text = str(value or "").strip()
    if not text or len(text) > max_length:
        raise APIError(400, f"{label} is required and must be at most {max_length} characters.")
    return text


def _business_date(value: Any, label: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as error:
        raise APIError(400, f"{label} must be a valid ISO date.") from error


def _build_state(
    events: list[dict[str, Any]], sample_data: bool = False
) -> dict[str, Any]:
    numberer = InvoiceNumberer()
    state: dict[str, Any] = {
        "ledger": StockLedger(),
        "invoices": [],
        "productions": [],
        "productionDates": [],
        "numberer": numberer,
        "sampleData": sample_data,
    }
    if sample_data:
        benchmark = run_benchmark()
        numberer.next(benchmark["invoice_a"].date)
        state["ledger"] = benchmark["ledger"]
        state["invoices"] = [benchmark["invoice_a"]]
        state["productions"] = [benchmark["run"]]
        state["productionDates"] = [benchmark["invoice_a"].date]
    for event in events:
        _apply_event(state, event)
    return state


def _apply_event(state: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    payload = event["payload"]
    ledger: StockLedger = state["ledger"]
    event_id = event["id"]

    if event["kind"] == "receipt":
        item = _required_text(payload.get("item"), "Item", 80)
        entry_type = str(payload.get("entryType", "receipt"))
        if item not in ITEM_META:
            raise APIError(400, "Choose an item from the KARAI inventory.")
        if entry_type not in ("receipt", "opening"):
            raise APIError(400, "Choose a purchase receipt or opening balance.")
        if entry_type == "receipt" and ITEM_META[item][0] == "finished":
            raise APIError(400, "Finished goods can be added as an opening balance or production output.")
        qty = _quantity(payload.get("quantity"), "Quantity")
        unit_cost = _quantity(payload.get("unitCost"), "Unit cost", allow_zero=True)
        movement_kind = Kind.OPENING if entry_type == "opening" else Kind.RECEIPT
        source_type = "opening_balance" if entry_type == "opening" else "purchase"
        ledger.post(
            item, movement_kind, qty, source_type,
            f"OB-{event_id}" if entry_type == "opening" else f"PUR-{event_id}",
            to_paise(unit_cost),
            note="User-entered opening balance" if entry_type == "opening" else "User-entered stock receipt",
        )
        label = "Opening balance" if entry_type == "opening" else "Receipt"
        return {"message": f"{label}: {qty} {ITEM_META[item][1]} of {item}."}

    if event["kind"] == "production":
        batches = _quantity(payload.get("batches"), "Batches")
        good_output = _quantity(payload.get("goodOutput"), "Good output")
        run_date = _business_date(payload.get("date"), "Run date")
        input_values = payload.get("consumed", {})
        if not isinstance(input_values, dict):
            raise APIError(400, "Production material quantities must be an object.")
        consumed = {
            line.item: _quantity(input_values.get(line.item, "0"), f"{line.item} used", allow_zero=True)
            for line in BOM.lines
        }
        damaged = {
            "200 g pouch": _quantity(payload.get("damagedPouches", "0"), "Damaged pouches", allow_zero=True)
        }
        run_id = f"PR-{event_id}"
        result = run_production(
            ledger, BOM, run_id, consumed, good_output, damaged=damaged, batches=batches
        )
        labour = to_paise(_quantity(payload.get("labour", "0"), "Labour cost", allow_zero=True))
        utilities = to_paise(_quantity(payload.get("utilities", "0"), "Utilities cost", allow_zero=True))
        add_conversion_costs(ledger, result, labour, utilities)
        state["productions"].append(result)
        state["productionDates"].append(run_date)
        return {"message": f"Production run {run_id} posted with {good_output} good packs."}

    if event["kind"] == "invoice":
        customer = _required_text(payload.get("customer"), "Customer", 80)
        customer_state = _required_text(payload.get("state"), "Customer state", 80)
        qty = _quantity(payload.get("quantity"), "Quantity")
        price = to_paise(_quantity(payload.get("unitPrice"), "Unit price"))
        invoice_date = _business_date(payload.get("date"), "Invoice date")
        invoice = approve_and_invoice(
            ledger,
            [(FG, qty, price)],
            customer,
            customer_state,
            lambda: state["numberer"].next(invoice_date),
            invoice_date,
        )
        dispatch(ledger, invoice)
        state["invoices"].append(invoice)
        return {"message": f"Invoice {invoice.number} posted and dispatched.", "invoiceNumber": invoice.number}

    if event["kind"] == "payment":
        invoice_number = _required_text(payload.get("invoiceNumber"), "Invoice number", 40)
        reference = _required_text(payload.get("reference"), "Payment reference", 50)
        amount = to_paise(_quantity(payload.get("amount"), "Payment amount"))
        invoice = next((item for item in state["invoices"] if item.number == invoice_number), None)
        if invoice is None:
            raise APIError(404, "Invoice was not found.")
        if any(existing_ref == reference for item in state["invoices"] for existing_ref, _ in item.payments):
            raise APIError(409, "That payment reference has already been used.")
        record_payment(invoice, amount, reference)
        return {"message": f"Payment {reference} recorded against {invoice.number}."}

    raise APIError(400, "Unknown transaction type.")
