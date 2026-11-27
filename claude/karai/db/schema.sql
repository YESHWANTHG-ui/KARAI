-- KARAI PostgreSQL schema (Phase 1). Money = BIGINT paise. Quantities = NUMERIC(14,4).
CREATE TYPE role_t AS ENUM ('SALESMAN','ADMIN','PRODUCTION','AUDITOR','OWNER');
CREATE TYPE item_cat_t AS ENUM ('RAW','PACKAGING','FINISHED','WIP');
CREATE TYPE move_kind_t AS ENUM ('OPENING','RECEIPT','PRODUCTION_OUT','ADJUSTMENT_IN','ISSUE','DAMAGE','SALE','ADJUSTMENT_OUT','REVALUE');
CREATE TYPE order_status_t AS ENUM ('SUBMITTED','APPROVED','REJECTED','INVOICED','DISPATCHED');
CREATE TYPE inv_status_t AS ENUM ('POSTED','CANCELLED');

CREATE TABLE users (id BIGSERIAL PRIMARY KEY, username TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role role_t NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE units (code TEXT PRIMARY KEY, dimension TEXT NOT NULL, to_base NUMERIC(14,6) NOT NULL CHECK (to_base > 0));
CREATE TABLE customers (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL, gstin TEXT, state TEXT NOT NULL,
  salesman_id BIGINT REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE suppliers (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL, gstin TEXT, state TEXT NOT NULL);

CREATE TABLE items (id BIGSERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL, category item_cat_t NOT NULL,
  unit TEXT NOT NULL REFERENCES units(code), hsn TEXT, gst_rate_bp INT NOT NULL DEFAULT 500 CHECK (gst_rate_bp >= 0),
  pack_size_g INT, reorder_level NUMERIC(14,4) NOT NULL DEFAULT 0);
CREATE TABLE product_prices (id BIGSERIAL PRIMARY KEY, item_id BIGINT NOT NULL REFERENCES items(id),
  price_paise BIGINT NOT NULL CHECK (price_paise >= 0), effective_from DATE NOT NULL, UNIQUE (item_id, effective_from));

CREATE TABLE boms (id BIGSERIAL PRIMARY KEY, product_id BIGINT NOT NULL REFERENCES items(id),
  version INT NOT NULL DEFAULT 1, batch_expected_output NUMERIC(14,4) NOT NULL CHECK (batch_expected_output > 0),
  active BOOLEAN NOT NULL DEFAULT TRUE, UNIQUE (product_id, version));
CREATE TABLE bom_items (id BIGSERIAL PRIMARY KEY, bom_id BIGINT NOT NULL REFERENCES boms(id) ON DELETE CASCADE,
  item_id BIGINT NOT NULL REFERENCES items(id), std_qty NUMERIC(14,4) NOT NULL CHECK (std_qty > 0), UNIQUE (bom_id, item_id));

CREATE TABLE purchases (id BIGSERIAL PRIMARY KEY, supplier_id BIGINT NOT NULL REFERENCES suppliers(id), bill_no TEXT,
  bill_date DATE NOT NULL, created_by BIGINT NOT NULL REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE purchase_items (id BIGSERIAL PRIMARY KEY, purchase_id BIGINT NOT NULL REFERENCES purchases(id),
  item_id BIGINT NOT NULL REFERENCES items(id), qty NUMERIC(14,4) NOT NULL CHECK (qty > 0),
  rate_paise NUMERIC(14,4) NOT NULL CHECK (rate_paise >= 0), batch_no TEXT, expiry DATE);

CREATE TABLE orders (id BIGSERIAL PRIMARY KEY, customer_id BIGINT NOT NULL REFERENCES customers(id),
  salesman_id BIGINT NOT NULL REFERENCES users(id), status order_status_t NOT NULL DEFAULT 'SUBMITTED',
  client_uuid UUID UNIQUE,  -- idempotent offline sync
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), decided_by BIGINT REFERENCES users(id), decided_at TIMESTAMPTZ);
CREATE TABLE order_items (id BIGSERIAL PRIMARY KEY, order_id BIGINT NOT NULL REFERENCES orders(id),
  item_id BIGINT NOT NULL REFERENCES items(id), qty NUMERIC(14,4) NOT NULL CHECK (qty > 0), price_paise BIGINT NOT NULL CHECK (price_paise >= 0));

CREATE TABLE invoices (id BIGSERIAL PRIMARY KEY, number TEXT UNIQUE NOT NULL, fy TEXT NOT NULL, order_id BIGINT REFERENCES orders(id),
  customer_id BIGINT NOT NULL REFERENCES customers(id), invoice_date DATE NOT NULL, place_of_supply TEXT NOT NULL,
  taxable_paise BIGINT NOT NULL, cgst_paise BIGINT NOT NULL DEFAULT 0, sgst_paise BIGINT NOT NULL DEFAULT 0, igst_paise BIGINT NOT NULL DEFAULT 0,
  total_paise BIGINT NOT NULL, status inv_status_t NOT NULL DEFAULT 'POSTED', cancelled_by_credit_note BIGINT,
  created_by BIGINT NOT NULL REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (total_paise = taxable_paise + cgst_paise + sgst_paise + igst_paise),
  CHECK ((igst_paise = 0) OR (cgst_paise = 0 AND sgst_paise = 0)));
CREATE TABLE invoice_items (id BIGSERIAL PRIMARY KEY, invoice_id BIGINT NOT NULL REFERENCES invoices(id),
  item_id BIGINT NOT NULL REFERENCES items(id), hsn TEXT, qty NUMERIC(14,4) NOT NULL CHECK (qty > 0),
  price_paise BIGINT NOT NULL, taxable_paise BIGINT NOT NULL, cgst_paise BIGINT NOT NULL, sgst_paise BIGINT NOT NULL, igst_paise BIGINT NOT NULL);
CREATE TABLE credit_notes (id BIGSERIAL PRIMARY KEY, number TEXT UNIQUE NOT NULL, invoice_id BIGINT NOT NULL REFERENCES invoices(id),
  reason TEXT NOT NULL, created_by BIGINT NOT NULL REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE dispatches (id BIGSERIAL PRIMARY KEY, invoice_id BIGINT UNIQUE NOT NULL REFERENCES invoices(id),
  dispatched_by BIGINT NOT NULL REFERENCES users(id), dispatched_at TIMESTAMPTZ NOT NULL DEFAULT now(), vehicle TEXT);
CREATE TABLE payments (id BIGSERIAL PRIMARY KEY, invoice_id BIGINT NOT NULL REFERENCES invoices(id),
  amount_paise BIGINT NOT NULL CHECK (amount_paise > 0), mode TEXT, ref TEXT, paid_on DATE NOT NULL,
  created_by BIGINT NOT NULL REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE production_runs (id BIGSERIAL PRIMARY KEY, code TEXT UNIQUE NOT NULL, bom_id BIGINT NOT NULL REFERENCES boms(id),
  batches NUMERIC(8,2) NOT NULL DEFAULT 1, expected_output NUMERIC(14,4) NOT NULL, good_output NUMERIC(14,4) NOT NULL CHECK (good_output >= 0),
  tolerance_pct NUMERIC(5,2) NOT NULL DEFAULT 3, labour_paise BIGINT NOT NULL DEFAULT 0, gas_power_paise BIGINT NOT NULL DEFAULT 0,
  material_cost_paise BIGINT NOT NULL, total_cost_paise BIGINT NOT NULL, run_date DATE NOT NULL,
  created_by BIGINT NOT NULL REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE production_consumption (id BIGSERIAL PRIMARY KEY, run_id BIGINT NOT NULL REFERENCES production_runs(id),
  item_id BIGINT NOT NULL REFERENCES items(id), planned_qty NUMERIC(14,4) NOT NULL, issued_qty NUMERIC(14,4) NOT NULL,
  damaged_qty NUMERIC(14,4) NOT NULL DEFAULT 0, variance_pct NUMERIC(8,2) NOT NULL, flagged BOOLEAN NOT NULL);
CREATE TABLE production_outputs (id BIGSERIAL PRIMARY KEY, run_id BIGINT NOT NULL REFERENCES production_runs(id),
  item_id BIGINT NOT NULL REFERENCES items(id), good_qty NUMERIC(14,4) NOT NULL, yield_variance_pct NUMERIC(8,2) NOT NULL, flagged BOOLEAN NOT NULL);

CREATE TABLE stock_batches (id BIGSERIAL PRIMARY KEY, item_id BIGINT NOT NULL REFERENCES items(id), batch_no TEXT NOT NULL, expiry DATE, UNIQUE (item_id, batch_no));
-- Append-only ledger. Balances are derived (SUM), never stored/overwritten.
CREATE TABLE stock_movements (id BIGSERIAL PRIMARY KEY, item_id BIGINT NOT NULL REFERENCES items(id), batch_id BIGINT REFERENCES stock_batches(id),
  kind move_kind_t NOT NULL, qty_delta NUMERIC(14,4) NOT NULL, unit_cost_paise NUMERIC(18,6) NOT NULL DEFAULT 0, value_delta_paise NUMERIC(20,6) NOT NULL,
  source_type TEXT NOT NULL, source_id TEXT NOT NULL, created_by BIGINT REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK ((kind = 'REVALUE' AND qty_delta = 0) OR (kind IN ('OPENING','RECEIPT','PRODUCTION_OUT','ADJUSTMENT_IN') AND qty_delta > 0)
         OR (kind IN ('ISSUE','DAMAGE','SALE','ADJUSTMENT_OUT') AND qty_delta < 0)));
CREATE INDEX ix_moves_item_time ON stock_movements (item_id, created_at);
CREATE INDEX ix_moves_source ON stock_movements (source_type, source_id);
CREATE TABLE expenses (id BIGSERIAL PRIMARY KEY, run_id BIGINT REFERENCES production_runs(id), kind TEXT NOT NULL, amount_paise BIGINT NOT NULL CHECK (amount_paise >= 0),
  created_by BIGINT NOT NULL REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);  -- variance_tolerance_pct=3, seller_state='Tamil Nadu'
CREATE TABLE audit_logs (id BIGSERIAL PRIMARY KEY, user_id BIGINT REFERENCES users(id), action TEXT NOT NULL, entity TEXT NOT NULL,
  entity_id TEXT, before JSONB, after JSONB, at TIMESTAMPTZ NOT NULL DEFAULT now());

-- Immutability guards
CREATE FUNCTION forbid_change() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION '% on % is not allowed; use reversal/credit note', TG_OP, TG_TABLE_NAME; END $$ LANGUAGE plpgsql;
CREATE TRIGGER trg_moves_immutable BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_audit_immutable BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_invoice_nodelete BEFORE DELETE ON invoices FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_invitems_immutable BEFORE UPDATE OR DELETE ON invoice_items FOR EACH ROW EXECUTE FUNCTION forbid_change();
