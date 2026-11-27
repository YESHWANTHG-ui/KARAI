# KARAI — Factory Intelligence (Order-to-Audit for small food manufacturers)

## Status (engine + local interactive dashboard)
| Done & tested | Next |
|---|---|
| Ledger, weighted-avg valuation, units, BOM production engine, variances, costing, GST, order->invoice->dispatch, payments, ageing, benchmark, SQLite persistence, role-based local sign-in and transaction dashboard | Multi-user network deployment, password recovery, item/customer setup, migrations, PDF/Excel exports, PWA |
| PostgreSQL schema (`db/schema.sql`) with immutability triggers | Docker Compose, seed script wrapping `run_benchmark()` |

## Run

Start the dashboard from PowerShell:

```powershell
cd backend
python -m app.dashboard
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). On first run, create the workspace OWNER login. Choose **Load sample benchmark figures** only if you want the example transactions; otherwise the workspace starts empty so you can enter your own opening inventory.

The OWNER can add individual accounts in **Users & access**. Accounts have separate roles:
* **OWNER** — all views and entries; can create any role.
* **ADMIN** — all views and entries; cannot create OWNER accounts.
* **PRODUCTION** — production, inventory receipts, and audit.
* **SALESMAN** — sales invoices, dispatch, and customer payments.
* **AUDITOR** — read-only access to the operational and finance views.

Use **＋ New entry** to post opening balances or purchase receipts, production runs, sales invoices, and customer payments. The dashboard recalculates from saved events; invalid/short-stock transactions are rejected. SQLite data is stored locally in `backend/karai.sqlite`; passwords are salted and hashed. The app binds to `127.0.0.1` by default and is intended for local development, not internet-facing deployment. Press `Ctrl+C` in the server terminal to stop it.

Run the unit tests and benchmark from `backend`:

```
python -m unittest discover -s tests -t . -v
python -m app.core.benchmark
```
The engine, API server, and dashboard require only Python's standard library.

## Method & assumptions
* Money = integer paise; quantities/unit costs = `Decimal`; floats raise `TypeError`.
* Stock = append-only movements, each with a source document; balances derived; negative stock rejected; production is all-or-nothing.
* Valuation: **moving weighted average** per item. Flour = (100x42 + 60x45)/160 = Rs 43.125/kg.
* Production cost uses actual consumption (incl. 6 damaged pouches => 194 pouches) + 9 cartons + labour 1,200 + gas/power 600
  = 1,725 + 1,470 + 240 + 485 + 135 + 1,800 = **Rs 5,855**; /188 good packets = **Rs 31.14/packet**.
* Variance flags apply to raw materials and yield (tolerance 3%, strictly greater). Packaging variance is recorded but not flagged by default
  (`flag_packaging_variance`), because packaging follows output. Pouches = -3.00% (not > 3%); cartons = -10% (see below).
* **Benchmark assumption:** 9 cartons used as supplied although 188 packets/20 = 9.4 -> 10 cartons; value preserved, not changed.
* **Assumption:** opening finished-goods cost is not given, so it is valued at Rs 0; costing reports use production-run cost, not FG average.
* Stock leaves only at dispatch; invoice numbers are not consumed by rejected (short-stock) attempts. Educational prototype: no GST-portal integration.

## Benchmark results (verified by tests)
Flour 120 kg, Oil 19.5 L, Spice 3.8 kg, Pouch 306, Carton 21, FG 238 -> 88; yield -6%, oil +5% (both flagged);
Invoice A 7,500 + CGST 187.50 + SGST 187.50 = 7,875; paid 4,000, outstanding 3,875; Distributor B short 32 (IGST 300 on 6,000 if later invoiced).
