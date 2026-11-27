const state = { data: null, user: null, view: "overview", toastTimer: null };
const root = document.querySelector("#viewRoot");
const toast = document.querySelector("#toast");

const money = (paise) => new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2,
}).format(paise / 100);
const shortMoney = (paise) => {
  const value = paise / 100;
  if (value >= 100000) return `₹${(value / 100000).toFixed(2)}L`;
  if (value >= 1000) return `₹${(value / 1000).toFixed(1)}k`;
  return money(paise);
};
const quantity = (value) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(Number(value));
const dateLabel = (iso) => new Intl.DateTimeFormat("en-IN", {
  day: "2-digit", month: "short", year: "numeric",
}).format(new Date(`${iso}T12:00:00`));
const yieldVariance = (production) => Number(production.expectedOutput)
  ? (Number(production.goodOutput) / Number(production.expectedOutput) - 1) * 100
  : 0;
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));
const percent = (value) => `${Number(value) > 0 ? "+" : ""}${Number(value).toFixed(2)}%`;

const views = {
  overview: { crumb: "OVERVIEW", title: "Factory pulse", sub: "Here’s the pulse of your production floor today." },
  production: { crumb: "PRODUCTION", title: "Production studio", sub: "Batch output and costing from posted production runs." },
  inventory: { crumb: "INVENTORY", title: "Inventory observatory", sub: "Live closing balances derived from the append-only stock ledger." },
  finance: { crumb: "FINANCE", title: "Finance & receivables", sub: "Posted invoices, collected payments and outstanding balances." },
  audit: { crumb: "AUDIT TRAIL", title: "Ledger, line by line", sub: "Source-referenced movements from saved transactions." },
  users: { crumb: "USERS & ACCESS", title: "People on the floor", sub: "Create separate accounts with role-based access." },
};

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("is-visible");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toast.classList.remove("is-visible"), 2600);
}

async function api(path, method = "GET", payload) {
  const options = { method, credentials: "same-origin", cache: "no-store" };
  if (payload !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(body.error || `Request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return body;
}

function configureUser(user) {
  state.user = user;
  if (!user.views.includes(state.view)) state.view = "overview";
  const initials = user.displayName.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
  document.querySelector("#profileAvatar").textContent = initials;
  document.querySelector("#profileName").textContent = user.displayName;
  document.querySelector("#profileRole").textContent = user.role;
  document.querySelector("#userLabel").textContent = `${user.displayName} · ${user.role}`;
  document.querySelectorAll(".nav-link[data-view]").forEach((link) => {
    link.hidden = !user.views.includes(link.dataset.view);
  });
  document.querySelector("#newEntry").hidden = user.actions.length === 0;
  document.querySelector("#appShell").hidden = false;
  document.querySelector("#authScreen").hidden = true;
  document.querySelector(".demo-badge").innerHTML = "<span></span> LOCAL / PERSISTED";
}

function inventoryRow(item, maxQty = 320, expanded = false) {
  const width = Math.min(100, Number(item.onHand) / maxQty * 100);
  const categoryLabel = item.category === "raw" ? "RAW MATERIAL" : item.category.toUpperCase();
  return `<div class="inventory-row" data-category="${escapeHtml(item.category)}" data-name="${escapeHtml(item.name.toLowerCase())}">
    <div><div class="item-name">${escapeHtml(item.name)}</div><div class="item-meta">${categoryLabel} · ${escapeHtml(item.unit)}</div></div>
    <div class="stock-bar"><span class="${Number(item.onHand) < 20 ? "low" : ""}" style="width:${width}%"></span></div>
    <div class="stock-qty">${quantity(item.onHand)}<small>${escapeHtml(item.unit)}</small></div>
    ${expanded ? `<div class="stock-value">${money(item.valuePaise)}</div>` : ""}
  </div>`;
}

function metric(label, value, note, glyph, spark, noteClass = "") {
  return `<article class="metric">
    <div class="metric-top"><span>${label}</span><span class="metric-glyph">${glyph}</span></div>
    <div class="metric-value">${value}</div>
    <div class="metric-foot"><span>${note}</span><span class="${noteClass}">LEDGER</span></div>
    <svg class="metric-spark" viewBox="0 0 72 33" aria-hidden="true"><path d="${spark}"/></svg>
  </article>`;
}

function flowMarkup(data, large = false) {
  const { production, inventory } = data;
  const actualUse = (item) => production.variances.find((variance) => variance.name === item)?.actual || "0";
  const finished = inventory.find((item) => item.category === "finished");
  const batches = Number(production.expectedOutput) / 200;
  const stages = [
    { label: "RAW INPUTS", value: "03", unit: "materials", detail: `${quantity(actualUse("Flour"))}kg flour · ${quantity(actualUse("Cooking oil"))}L oil · ${quantity(actualUse("Salt and spice mix"))}kg spice`, fill: 100 },
    { label: "BOM BATCH", value: quantity(batches), unit: "runs", detail: `${production.runId} · ${production.product}`, fill: 100 },
    { label: "GOOD YIELD", value: quantity(production.goodOutput), unit: "packs", detail: production.expectedOutput === "0" ? "no production runs yet" : `${percent(yieldVariance(production))} to plan`, fill: Number(production.expectedOutput) ? Number(production.goodOutput) / Number(production.expectedOutput) * 100 : 0 },
    { label: "FINISHED", value: quantity(finished.onHand), unit: "packs", detail: "after dispatch", fill: Number(production.expectedOutput) ? Number(finished.onHand) / Number(production.expectedOutput) * 100 : 0 },
  ];
  return `<div class="${large ? "production-flow-large" : ""}">
    <div class="flow">
      ${stages.map((stage, index) => `${index ? '<div class="flow-arrow" aria-hidden="true">→</div>' : ""}
        <div class="flow-stage"><div class="flow-label">${stage.label}</div>
          <div class="flow-value">${stage.value}<span class="flow-unit">${stage.unit}</span></div>
          <div class="flow-detail">${stage.detail}</div>
          <div class="yield-track"><span class="yield-fill" style="width:${Math.max(3, stage.fill)}%"></span></div>
        </div>`).join("")}
    </div>
  </div>`;
}

function varianceRows(variances) {
  return variances.map((variance) => `<tr>
    <td>${escapeHtml(variance.name)}</td>
    <td class="mono">${quantity(variance.planned)}</td>
    <td class="mono">${quantity(variance.actual)}</td>
    <td class="mono">${percent(variance.percent)}</td>
    <td><span class="status-pill ${variance.flagged ? "flag" : "ok"}">${variance.flagged ? "REVIEW" : "WITHIN"}</span></td>
  </tr>`).join("");
}

function activityRows(activity) {
  return [...activity].reverse().map((entry) => `<tr>
    <td class="mono">${String(entry.sequence).padStart(3, "0")}</td>
    <td>${escapeHtml(entry.item)}</td>
    <td><span class="status-pill ${entry.kind === "DAMAGE" ? "flag" : "ok"}">${escapeHtml(entry.kind.replaceAll("_", " "))}</span></td>
    <td class="mono">${Number(entry.quantity) > 0 ? "+" : ""}${quantity(entry.quantity)}</td>
    <td class="mono">${quantity(entry.balance)}</td>
    <td class="mono">${escapeHtml(entry.source)}</td>
  </tr>`).join("");
}

function overview(data) {
  const { production, invoice, distributor, inventory } = data;
  const { summary } = data;
  const flagged = production.variances.filter((variance) => variance.flagged);
  const previewItems = ["Flour", "Cooking oil", "200 g pouch", "Murukku 200 g"]
    .map((name) => inventory.find((item) => item.name === name));
  const shortageMarkup = Number(distributor.shortage) > 0 ? `<li class="alert-item gold"><span class="alert-marker gold"></span><span class="alert-copy"><strong>120-pack availability check</strong><small>${quantity(distributor.available)} on hand for ${quantity(distributor.requested)} requested. No invoice created.</small></span><span class="alert-impact">−${quantity(distributor.shortage)}</span></li>` : "";
  const flagsMarkup = flagged.map((variance) => `<li class="alert-item">
      <span class="alert-marker"></span><span class="alert-copy"><strong>${escapeHtml(variance.name)} variance</strong>
      <small>${quantity(variance.actual)} actual vs ${quantity(variance.planned)} planned for the run.</small></span>
      <span class="alert-impact">${percent(variance.percent)}</span></li>`).join("");
  return `<section class="metrics">
      ${metric("GOOD OUTPUT", `${quantity(production.goodOutput)} <small>packs</small>`, production.expectedOutput === "0" ? "no production posted" : `${percent(yieldVariance(production))} vs planned yield`, "◈", "M2 25 L13 21 L23 23 L34 12 L45 17 L56 9 L70 12", "metric-alert")}
      ${metric("PRODUCTION COST", shortMoney(production.totalCostPaise), `${money(production.costPerPacketPaise)} per good pack`, "⌁", "M2 27 L14 19 L25 21 L36 14 L47 15 L57 7 L70 10")}
      ${metric("OPEN RECEIVABLE", money(summary.receivablePaise), `${shortMoney(summary.collectedPaise)} collected · ${summary.invoiceCount} invoices`, "◷", "M2 8 L14 12 L26 9 L38 18 L50 16 L60 24 L70 21", summary.receivablePaise ? "metric-alert" : "metric-note")}
      ${metric("STOCK AT COST", shortMoney(summary.inventoryValuePaise), `${inventory.length} tracked inventory lines`, "▤", "M2 22 L14 17 L26 18 L38 9 L49 13 L60 6 L70 9")}
    </section>
    <section class="overview-grid">
      <article class="panel production-panel">
        <header class="panel-head"><div><div class="panel-kicker">01 / MATERIAL → FINISHED GOODS</div><h2 class="panel-title">Today’s production flow</h2><div class="panel-subtitle">Latest posted run traced through the live stock ledger.</div></div>
          <button class="subtle-link" data-view="production">OPEN STUDIO ↗</button></header>
        <div class="run-strip"><span class="run-id">${escapeHtml(production.runId)} · ${escapeHtml(production.product)}</span><span class="run-status">● POSTED</span><span class="run-date">${dateLabel(production.date)}</span></div>
        ${flowMarkup(data)}
        <div class="cost-band"><div class="cost-caption">FULLY ABSORBED COST<strong>${money(production.totalCostPaise)}</strong></div>
          <div class="cost-breakdown">MATERIALS <b>${money(production.materialCostPaise)}</b><br>LABOUR + UTILITIES <b>${money(production.labourPaise + production.utilitiesPaise)}</b></div></div>
      </article>
      <article class="panel alerts-panel">
        <header class="panel-head"><div><div class="panel-kicker">02 / ATTENTION REQUIRED</div><h2 class="panel-title">On the radar</h2><div class="panel-subtitle">Exceptions surfaced by the engine.</div></div><span class="alert-count">${flagged.length + (distributor.shortage !== "0" ? 1 : 0)}</span></header>
        <ul class="alert-list">${flagsMarkup}${shortageMarkup || '<li class="alert-item"><span class="alert-marker gold"></span><span class="alert-copy"><strong>Stock availability</strong><small>There is enough finished stock for a 120-pack order preview.</small></span></li>'}</ul>
        <div class="alert-foot"><span>!</span> Flags follow the configured 3% tolerance.</div>
      </article>
    </section>
    <section class="bottom-grid">
      <article class="panel inventory-preview"><header class="panel-head"><div><div class="panel-kicker">03 / CLOSING BALANCE</div><h2 class="panel-title">Inventory at a glance</h2><div class="panel-subtitle">Relative quantity visualization · latest ledger balance.</div></div><button class="subtle-link" data-view="inventory">ALL ITEMS ↗</button></header>
        ${previewItems.map((item) => inventoryRow(item)).join("")}
      </article>
      <article class="panel invoice-panel"><header class="panel-head"><div><div class="panel-kicker">04 / ORDER → CASH</div><h2 class="panel-title">Latest invoice</h2>      <div class="panel-subtitle">${invoice.number ? "Dispatched · invoice and payment status." : "Create your first invoice from a posted production run."}</div></div><button class="subtle-link" data-view="finance">FINANCE ↗</button></header>
        <div class="invoice-highlight"><div><small>${escapeHtml(invoice.number || "NO INVOICES YET")}</small><strong>${money(invoice.totalPaise)}</strong></div><div class="paid">COLLECTED<br><strong>${money(invoice.paidPaise)}</strong></div></div>
        <div class="invoice-details"><div class="invoice-detail"><small>CUSTOMER</small><strong>${escapeHtml(invoice.customer || "—")}</strong></div><div class="invoice-detail"><small>OUTSTANDING</small><strong>${money(invoice.outstandingPaise)}</strong></div><div class="invoice-detail"><small>CGST + SGST</small><strong>${money(invoice.cgstPaise + invoice.sgstPaise)}</strong></div><div class="invoice-detail"><small>PAYMENT REF</small><strong>${escapeHtml(invoice.payments[0]?.reference || "—")}</strong></div></div>
      </article>
    </section>`;
}

function productionView(data) {
  const { production } = data;
  const productionRows = [...data.productions].reverse().map((run) => `<tr><td class="mono">${escapeHtml(run.runId)}</td><td class="mono">${dateLabel(run.date)}</td><td class="mono">${quantity(run.goodOutput)} packs</td><td class="mono">${money(run.totalCostPaise)}</td></tr>`).join("") || '<tr><td colspan="4" class="empty-state">No production runs have been posted.</td></tr>';
  const materialWidth = production.totalCostPaise ? production.materialCostPaise / production.totalCostPaise * 100 : 0;
  const labourWidth = production.totalCostPaise ? production.labourPaise / production.totalCostPaise * 100 : 0;
  const utilityWidth = production.totalCostPaise ? production.utilitiesPaise / production.totalCostPaise * 100 : 0;
  return `<section class="section-layout">
    <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">PRODUCTION RUN / ${escapeHtml(production.runId)}</div><h2 class="panel-title">${escapeHtml(production.product)}</h2><div class="panel-subtitle">Expected ${quantity(production.expectedOutput)} packs · completed ${quantity(production.goodOutput)} packs.</div></div><span class="status-pill ${production.expectedOutput === "0" ? "flag" : "ok"}">${production.expectedOutput === "0" ? "NOT STARTED" : "POSTED"}</span></header>
      ${production.expectedOutput === "0" ? '<div class="readonly-note">No production run yet. Use ＋ New entry to enter material consumption and good output.</div>' : ""}
      ${flowMarkup(data, true)}
      <table class="variance-table"><thead><tr><th>MATERIAL / CHECK</th><th>PLAN</th><th>ACTUAL</th><th>VARIANCE</th><th>STATUS</th></tr></thead><tbody>${varianceRows(production.variances)}</tbody></table>
    </article>
    <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">COST COMPOSITION</div><h2 class="panel-title">What the run cost</h2><div class="panel-subtitle">Total cost divided by good output.</div></div></header>
      <div class="finance-total"><small>TOTAL ABSORBED COST</small><strong>${money(production.totalCostPaise)}</strong><span>${money(production.costPerPacketPaise)} / good pack</span></div>
      <div class="cost-stack"><span class="materials" style="width:${materialWidth}%"></span><span class="labour" style="width:${labourWidth}%"></span><span class="utilities" style="width:${utilityWidth}%"></span></div>
      <div class="legend"><span><i class="materials"></i>Materials ${money(production.materialCostPaise)}</span><span><i class="labour"></i>Labour ${money(production.labourPaise)}</span><span><i class="utilities"></i>Utilities ${money(production.utilitiesPaise)}</span></div>
      <div class="shortage-box"><strong>Yield note</strong><p>${quantity(production.goodOutput)} good packs from ${quantity(production.expectedOutput)} planned. The engine flags yield variance beyond the configured 3% tolerance.</p></div>
      <div class="panel-head"><div><div class="panel-kicker">RUN HISTORY</div><h2 class="panel-title">Posted production</h2></div></div>
      <div class="audit-scroll"><table class="movement-table"><thead><tr><th>RUN</th><th>DATE</th><th>OUTPUT</th><th>COST</th></tr></thead><tbody>${productionRows}</tbody></table></div>
    </article>
  </section>`;
}

function inventoryView(data) {
  const sortedItems = [...data.inventory].sort((a, b) => a.category.localeCompare(b.category) || a.name.localeCompare(b.name));
  const maxQty = Math.max(...sortedItems.map((item) => Number(item.onHand)), 1);
  return `<section class="section-layout">
    <article class="panel section-panel section-wide"><header class="panel-head"><div><div class="panel-kicker">INVENTORY OBSERVATORY / CLOSING</div><h2 class="panel-title">Stock position</h2><div class="panel-subtitle">Balances are derived from movements; quantity bars are relative to the largest line.</div></div><span class="status-pill ok">${sortedItems.length} ITEMS</span></header>
      <div class="inventory-tools"><input id="inventorySearch" class="search-input" type="search" placeholder="Search inventory…" aria-label="Search inventory"><select id="categoryFilter" class="filter-select" aria-label="Filter by category"><option value="all">All categories</option><option value="raw">Raw materials</option><option value="packaging">Packaging</option><option value="finished">Finished goods</option></select></div>
      <div class="inventory-table"><div class="inventory-heading"><span>ITEM / CATEGORY</span><span>RELATIVE BALANCE</span><span style="text-align:right">ON HAND</span><span style="text-align:right">VALUE AT COST</span></div>
      <div id="inventoryRows">${sortedItems.map((item) => inventoryRow(item, maxQty, true)).join("")}</div><div class="empty-state" id="inventoryEmpty" hidden>No inventory lines match this filter.</div></div>
    </article>
    <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">ORDER AVAILABILITY</div><h2 class="panel-title">${escapeHtml(data.distributor.name)}</h2><div class="panel-subtitle">Availability check · no invoice was issued.</div></div></header>
      <div class="finance-total"><small>FINISHED STOCK AVAILABLE</small><strong>${quantity(data.distributor.available)} <small>packs</small></strong><span>Requested ${quantity(data.distributor.requested)} packs</span></div>
      <div class="shortage-box"><strong>${Number(data.distributor.shortage) ? `${quantity(data.distributor.shortage)} packs short` : "Stock available for this preview"}</strong><p>This is a live 120-pack availability preview only; it is not a sales order and has not changed stock.</p></div>
      <div class="panel-head"><div><div class="panel-kicker">LATEST MOVEMENTS</div><h2 class="panel-title">Ledger activity</h2></div><button class="subtle-link" data-view="audit">FULL AUDIT ↗</button></div>
    </article>
  </section>`;
}

function financeView(data) {
  const invoice = data.invoice;
  const collectedWidth = invoice.totalPaise ? invoice.paidPaise / invoice.totalPaise * 100 : 0;
  const outstandingWidth = invoice.totalPaise ? invoice.outstandingPaise / invoice.totalPaise * 100 : 0;
  const invoiceRows = [...data.invoices].reverse().map((item) => `<tr><td class="mono">${escapeHtml(item.number)}</td><td>${escapeHtml(item.customer)}</td><td class="mono">${dateLabel(item.date)}</td><td class="mono">${money(item.totalPaise)}</td><td class="mono">${money(item.outstandingPaise)}</td></tr>`).join("") || '<tr><td colspan="5" class="empty-state">No invoices yet. Post an invoice to see it here.</td></tr>';
  const ageingRows = Object.entries(data.ageing).map(([bucket, amount]) => {
    const width = data.summary.receivablePaise ? Number(amount) / data.summary.receivablePaise * 100 : 0;
    return `<div class="aging-row"><span>${escapeHtml(bucket)}</span><div class="aging-line"><span style="width:${width}%"></span></div><strong>${money(amount)}</strong></div>`;
  }).join("");
  return `<section class="section-layout">
    <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">RECEIVABLES / ${dateLabel(invoice.date).toUpperCase()}</div><h2 class="panel-title">Cash collected against invoice</h2><div class="panel-subtitle">${escapeHtml(invoice.customer)} · ${escapeHtml(invoice.number)}</div></div><span class="status-pill ok">DISPATCHED</span></header>
      <div class="finance-total"><small>${invoice.number ? "INVOICE TOTAL" : "INVOICE TOTAL / NO SALES YET"}</small><strong>${money(data.summary.revenuePaise)}</strong><span>All posted invoices · taxable ${money(data.invoices.reduce((sum, item) => sum + item.taxablePaise, 0))}</span></div>
      <div class="cost-stack"><span class="materials" style="width:${collectedWidth}%"></span><span class="utilities" style="width:${outstandingWidth}%"></span></div>
      <div class="legend"><span><i class="materials"></i>Collected ${money(invoice.paidPaise)}</span><span><i class="utilities"></i>Outstanding ${money(invoice.outstandingPaise)}</span></div>
      <table class="variance-table"><thead><tr><th>INVOICE</th><th>CUSTOMER</th><th>DATE</th><th>TOTAL</th><th>DUE</th></tr></thead><tbody>${invoiceRows}</tbody></table>
    </article>
    <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">COLLECTION DETAILS</div><h2 class="panel-title">Payment & tax split</h2><div class="panel-subtitle">Tamil Nadu · intra-state supply.</div></div></header>
      <div class="invoice-details">
        <div class="invoice-detail"><small>PAYMENT REFERENCE</small><strong>${escapeHtml(invoice.payments[0]?.reference || "—")}</strong></div><div class="invoice-detail"><small>PAYMENT RECEIVED</small><strong>${money(invoice.paidPaise)}</strong></div>
        <div class="invoice-detail"><small>CGST · 2.5%</small><strong>${money(invoice.cgstPaise)}</strong></div><div class="invoice-detail"><small>SGST · 2.5%</small><strong>${money(invoice.sgstPaise)}</strong></div>
        <div class="invoice-detail"><small>IGST</small><strong>${money(invoice.igstPaise)}</strong></div><div class="invoice-detail"><small>OUTSTANDING</small><strong>${money(invoice.outstandingPaise)}</strong></div>
      </div>
      <div class="panel-head"><div><div class="panel-kicker">AGEING / SNAPSHOT DATE</div><h2 class="panel-title">Receivables age</h2></div></div>
      <div class="aging-list">${ageingRows}</div>
    </article>
  </section>`;
}

async function renderUsers() {
  root.innerHTML = '<div class="loading-panel"><span class="loader"></span>Loading workspace accounts…</div>';
  try {
    const result = await api("/api/users");
    root.innerHTML = `<section class="section-layout">
      <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">ACCESS CONTROL / WORKSPACE</div><h2 class="panel-title">User accounts</h2><div class="panel-subtitle">Passwords are stored as salted PBKDF2 hashes; each account has its own role.</div></div></header>
        <div class="readonly-note">Create individual sign-ins for team members. Roles restrict both dashboard sections and transaction actions.</div>
        <table class="user-table"><thead><tr><th>NAME</th><th>USERNAME</th><th>ROLE</th></tr></thead><tbody>${result.users.map((user) => `<tr><td>${escapeHtml(user.displayName)}</td><td class="mono">${escapeHtml(user.username)}</td><td><span class="role-pill">${escapeHtml(user.role)}</span></td></tr>`).join("")}</tbody></table>
      </article>
      <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">ADD TEAM MEMBER</div><h2 class="panel-title">Create a login</h2><div class="panel-subtitle">Share the credentials directly with that person.</div></div></header>
        <form class="entry-form" id="createUserForm">
          <div class="field"><label for="newUserName">FULL NAME</label><input id="newUserName" name="displayName" autocomplete="name" required minlength="2" maxlength="80"></div>
          <div class="field"><label for="newUsername">USERNAME</label><input id="newUsername" name="username" autocomplete="username" pattern="[A-Za-z0-9._-]{3,32}" required><span class="field-help">3–32 letters, numbers, dots, dashes, or underscores.</span></div>
          <div class="field"><label for="newUserRole">ROLE</label><select id="newUserRole" name="role"><option>PRODUCTION</option><option>SALESMAN</option><option>AUDITOR</option><option>ADMIN</option>${state.user.role === "OWNER" ? "<option>OWNER</option>" : ""}</select></div>
          <div class="field"><label for="newUserPassword">TEMPORARY PASSWORD</label><input id="newUserPassword" name="password" type="password" autocomplete="new-password" minlength="10" required><span class="field-help">At least 10 characters; tell the user privately.</span></div>
          <div class="form-error" id="userFormError" hidden></div>
          <button class="button button-dark" type="submit">Create account</button>
        </form>
      </article>
    </section>`;
  } catch (error) {
    if (error.status === 401) {
      showAuth(false, "Your session expired. Please sign in again.");
      return;
    }
    root.innerHTML = `<section class="error-panel"><strong>Couldn’t load workspace accounts.</strong><p>${escapeHtml(error.message)}</p></section>`;
  }
}

function auditView(data) {
  return `<section class="section-layout">
    <article class="panel section-panel section-wide"><header class="panel-head"><div><div class="panel-kicker">APPEND-ONLY / SOURCE REFERENCED</div><h2 class="panel-title">Stock movement ledger</h2><div class="panel-subtitle">Most recent ${data.activity.length} movements in posting order. Opening balances are retained in the source ledger.</div></div><button class="text-button" id="copyInvoice">COPY INVOICE NO.</button></header>
      <div class="audit-tools"><span class="panel-subtitle">Snapshot date · ${dateLabel(data.asOf)} · newest first</span><button class="text-button" id="exportLedger">DOWNLOAD CSV ↓</button></div>
      <div class="audit-scroll"><table class="movement-table"><thead><tr><th>SEQ</th><th>ITEM</th><th>ENTRY</th><th>QTY Δ</th><th>BALANCE</th><th>SOURCE</th></tr></thead><tbody>${activityRows(data.activity)}</tbody></table></div>
    </article>
    <article class="panel section-panel"><header class="panel-head"><div><div class="panel-kicker">CONTROL CHECK</div><h2 class="panel-title">Ledger invariants</h2><div class="panel-subtitle">Engine-enforced controls on this snapshot.</div></div></header>
      <ul class="alert-list">
        <li class="alert-item"><span class="alert-marker gold"></span><span class="alert-copy"><strong>No negative stock</strong><small>Insufficient stock blocks issues and invoice creation.</small></span></li>
        <li class="alert-item"><span class="alert-marker gold"></span><span class="alert-copy"><strong>Atomic production</strong><small>All material issues roll back if any line cannot be posted.</small></span></li>
        <li class="alert-item"><span class="alert-marker gold"></span><span class="alert-copy"><strong>Dispatch-only sale</strong><small>Finished goods leave stock at dispatch, not order approval.</small></span></li>
      </ul>
    </article>
  </section>`;
}

const renderers = { overview, production: productionView, inventory: inventoryView, finance: financeView, audit: auditView };

function setView(view) {
  if (!views[view] || !state.data) return;
  if (!state.data.permissions.views.includes(view)) {
    showToast("Your account does not have access to this section.");
    return;
  }
  state.view = view;
  document.querySelectorAll(".nav-link").forEach((link) => {
    const active = link.dataset.view === view;
    link.classList.toggle("is-active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  document.querySelector("#crumb").textContent = views[view].crumb;
  document.querySelector("#pageTitle").textContent = views[view].title;
  document.querySelector("#pageSub").textContent = views[view].sub;
  if (view === "users") {
    renderUsers();
  } else {
    root.innerHTML = renderers[view](state.data);
  }
  if (view === "inventory") bindInventoryFilters();
  document.querySelector("#sidebar").classList.remove("is-open");
  document.querySelector("#scrim").classList.remove("is-open");
}

function bindInventoryFilters() {
  const search = document.querySelector("#inventorySearch");
  const filter = document.querySelector("#categoryFilter");
  const empty = document.querySelector("#inventoryEmpty");
  const applyFilter = () => {
    const term = search.value.trim().toLowerCase();
    let visible = 0;
    document.querySelectorAll("#inventoryRows .inventory-row").forEach((row) => {
      const match = row.dataset.name.includes(term) && (filter.value === "all" || row.dataset.category === filter.value);
      row.hidden = !match;
      if (match) visible += 1;
    });
    empty.hidden = visible !== 0;
  };
  search.addEventListener("input", applyFilter);
  filter.addEventListener("change", applyFilter);
}

function csvCell(value) {
  return `"${String(value).replaceAll('"', '""')}"`;
}

function exportCsv() {
  if (!state.data) return;
  const lines = [
    ["Sequence", "Item", "Movement", "Quantity delta", "Balance", "Source", "Note"],
    ...state.data.activity.map((item) => [item.sequence, item.item, item.kind, item.quantity, item.balance, item.source, item.note]),
  ];
  const csv = lines.map((row) => row.map(csvCell).join(",")).join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([`\uFEFF${csv}`], { type: "text/csv;charset=utf-8" }));
  link.download = `karai-ledger-${state.data.asOf}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  showToast("Ledger CSV downloaded.");
}

function showAuth(setupRequired, message = "") {
  state.user = null;
  state.view = "overview";
  document.querySelector("#appShell").hidden = true;
  const screen = document.querySelector("#authScreen");
  screen.hidden = false;
  screen.innerHTML = `<div class="auth-story"><a class="brand" href="#" aria-label="KARAI"><span class="brand-mark">K<span>.</span></span><span class="brand-copy"><strong>KARAI</strong><small>FACTORY INTELLIGENCE</small></span></a>
      <div class="auth-story-content"><div class="auth-story-kicker">ORDER TO AUDIT / LOCAL WORKSPACE</div><h1>Good work starts with <em>clear numbers.</em></h1><p>Production, inventory and collections in one place. Each team member signs in with their own role.</p></div>
      <div class="auth-foot">KARAI SYSTEMS · FACTORY INTELLIGENCE</div></div>
    <div class="auth-form-wrap"><div class="auth-card"><div class="brand"><span class="brand-mark">K<span>.</span></span><span class="brand-copy"><strong>KARAI</strong><small>FACTORY INTELLIGENCE</small></span></div>
      <div class="auth-story-kicker">${setupRequired ? "FIRST-TIME WORKSPACE SETUP" : "SECURE WORKSPACE SIGN-IN"}</div>
      <h2>${setupRequired ? "Create your owner login." : "Welcome back."}</h2>
      <p>${setupRequired ? "Set up the first OWNER account. You can create separate team logins once you’re in." : "Sign in with the username and password provided by your workspace owner."}</p>
      <form class="auth-form" id="authForm" autocomplete="on">
        ${setupRequired ? '<div class="field"><label for="authDisplayName">YOUR NAME</label><input id="authDisplayName" name="displayName" autocomplete="name" required minlength="2" maxlength="80"></div>' : ""}
        <div class="field"><label for="authUsername">USERNAME</label><input id="authUsername" name="username" autocomplete="username" required minlength="3" maxlength="32" ${setupRequired ? 'pattern="[A-Za-z0-9._-]{3,32}" title="Use 3–32 letters, numbers, dots, dashes, or underscores; no spaces."' : ""}></div>
        ${setupRequired ? '<span class="field-help">Dots are allowed, for example: yeshwanth.g. Do not include spaces.</span>' : ""}
        <div class="field"><label for="authPassword">PASSWORD</label><input id="authPassword" name="password" type="password" autocomplete="${setupRequired ? "new-password" : "current-password"}" required minlength="${setupRequired ? "10" : "1"}"></div>
        ${setupRequired ? '<span class="field-help">Choose at least 10 characters. This password cannot be recovered; an owner can create another account if needed.</span>' : ""}
        ${setupRequired ? '<label class="sample-choice"><input type="checkbox" name="sampleData"><span><strong>Load sample benchmark figures</strong><small>Optional. Leave unchecked to start with a clean inventory and enter your own figures.</small></span></label>' : ""}
        <div class="auth-error" id="authError" ${message ? "" : "hidden"}>${escapeHtml(message)}</div>
        <button class="button button-dark auth-submit" type="submit">${setupRequired ? "Create workspace & sign in" : "Sign in"}</button>
      </form>
      <div class="auth-secondary">Local workspace · user records are stored in SQLite on this computer.</div>
    </div></div>`;
  document.querySelector("#authForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const errorBox = document.querySelector("#authError");
    const submit = event.currentTarget.querySelector('[type="submit"]');
    submit.disabled = true;
    try {
      const payload = {
        username: String(form.get("username")).normalize("NFKC").trim(),
        password: form.get("password"),
      };
      if (setupRequired) {
        payload.displayName = form.get("displayName");
        payload.sampleData = form.get("sampleData") === "on";
      }
      const result = await api(setupRequired ? "/api/setup" : "/api/login", "POST", payload);
      configureUser(result.user);
      await loadData();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      submit.disabled = false;
    }
  });
  document.querySelector("#authUsername").focus();
}

function openEntryChooser() {
  const actions = state.user.actions.filter((action) => ["receipt", "production", "invoice", "payment"].includes(action));
  const labels = {
    receipt: ["Stock receipt", "Record a supplier delivery and unit cost."],
    production: ["Production run", "Post actual material use, output and conversion costs."],
    invoice: ["Sales invoice", "Check finished stock, invoice and dispatch."],
    payment: ["Customer payment", "Apply a payment to an open invoice."],
  };
  if (!actions.length) {
    showToast("Your account is read-only.");
    return;
  }
  document.querySelector("#entryContent").innerHTML = `<header class="entry-header"><div><div class="panel-kicker">NEW BUSINESS ENTRY</div><h2 id="entryTitle">What would you like to post?</h2><p>Entries are validated by the KARAI engine and saved to the local ledger.</p></div><button class="entry-close" data-close-entry aria-label="Close">×</button></header>
    <div class="entry-type-list">${actions.map((action) => `<button class="entry-type" data-entry-kind="${action}"><strong>${labels[action][0]}</strong><small>${labels[action][1]}</small></button>`).join("")}</div>`;
  document.querySelector("#entryDialog").showModal();
}

function entryField(label, name, value = "", options = {}) {
  const type = options.type || "number";
  const fieldId = `field-${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  const min = options.min !== undefined ? ` min="${options.min}"` : "";
  const step = options.step ? ` step="${options.step}"` : "";
  const required = options.required === false ? "" : " required";
  const inputValue = value !== "" ? ` value="${escapeHtml(value)}"` : "";
  return `<div class="field"><label for="${fieldId}">${label}</label><input id="${fieldId}" name="${name}" type="${type}"${min}${step}${inputValue}${required}${options.autocomplete ? ` autocomplete="${options.autocomplete}"` : ""}></div>`;
}

function openEntryForm(kind) {
  const data = state.data;
  const descriptions = {
    receipt: ["Stock receipt", "Add received quantities to an existing inventory item."],
    production: ["Production run", "Enter actual usage and good output. Insufficient stock blocks the whole run."],
    invoice: ["Sales invoice", "The engine checks finished stock, calculates GST and dispatches atomically."],
    payment: ["Customer payment", "Payment cannot exceed the selected invoice’s outstanding balance."],
  };
  let fields = "";
  if (kind === "receipt") {
    const itemOptions = data.inventory.map((item) => `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)} · ${escapeHtml(item.unit)}</option>`).join("");
    fields = `<div class="field"><label for="field-entryType">ENTRY TYPE</label><select id="field-entryType" name="entryType"><option value="receipt">Purchase receipt</option><option value="opening">Opening balance</option></select></div><div class="field"><label for="field-item">ITEM</label><select id="field-item" name="item">${itemOptions}</select></div>${entryField("QUANTITY", "quantity", "", { min: "0.001", step: "0.001" })}${entryField("UNIT COST (₹)", "unitCost", "", { min: "0", step: "0.01" })}`;
  } else if (kind === "production") {
    const defaults = { "Flour": "40", "Cooking oil": "10", "Salt and spice mix": "1.2", "200 g pouch": "200", "Carton": "10" };
    const inputs = Object.entries(defaults).map(([item, value]) => entryField(`${item.toUpperCase()} USED`, `used-${item}`, value, { min: "0", step: "0.001" })).join("");
    fields = `<div class="form-grid">${entryField("BATCHES", "batches", "1", { min: "0.01", step: "0.01" })}${entryField("GOOD OUTPUT (PACKS)", "goodOutput", "188", { min: "0.001", step: "0.001" })}</div><div class="form-grid">${inputs}</div><div class="form-grid">${entryField("DAMAGED POUCHES", "damagedPouches", "0", { min: "0", step: "0.001" })}${entryField("RUN DATE", "date", new Date().toISOString().slice(0, 10), { type: "date" })}</div><div class="form-grid">${entryField("LABOUR (₹)", "labour", "0", { min: "0", step: "0.01" })}${entryField("GAS + POWER (₹)", "utilities", "0", { min: "0", step: "0.01" })}</div>`;
  } else if (kind === "invoice") {
    fields = `<div class="form-grid">${entryField("CUSTOMER", "customer", "", { type: "text" })}${entryField("CUSTOMER STATE", "state", "Tamil Nadu", { type: "text" })}</div><div class="form-grid">${entryField("FINISHED PACKS", "quantity", "", { min: "0.001", step: "0.001" })}${entryField("UNIT PRICE (₹)", "unitPrice", "50", { min: "0.01", step: "0.01" })}</div>${entryField("INVOICE DATE", "date", new Date().toISOString().slice(0, 10), { type: "date" })}`;
  } else {
    const openInvoices = data.invoices.filter((invoice) => invoice.outstandingPaise > 0);
    if (!openInvoices.length) {
      showToast("There are no open invoices to receive payment against.");
      return;
    }
    const options = openInvoices.map((invoice) => `<option value="${escapeHtml(invoice.number)}">${escapeHtml(invoice.number)} · ${escapeHtml(invoice.customer)} · due ${money(invoice.outstandingPaise)}</option>`).join("");
    fields = `<div class="field"><label for="field-invoiceNumber">OPEN INVOICE</label><select id="field-invoiceNumber" name="invoiceNumber">${options}</select></div>${entryField("PAYMENT AMOUNT (₹)", "amount", "", { min: "0.01", step: "0.01" })}${entryField("PAYMENT REFERENCE", "reference", "", { type: "text" })}`;
  }
  document.querySelector("#entryContent").innerHTML = `<header class="entry-header"><div><div class="panel-kicker">NEW BUSINESS ENTRY / ${kind.toUpperCase()}</div><h2 id="entryTitle">${descriptions[kind][0]}</h2><p>${descriptions[kind][1]}</p></div><button class="entry-close" data-close-entry aria-label="Close">×</button></header>
    <form class="entry-form" id="transactionForm" data-kind="${kind}">${fields}<div class="form-error" id="transactionError" hidden></div>
      <div class="entry-form-footer"><small>Saved to the local transaction ledger.</small><div class="entry-actions"><button class="button button-light" type="button" data-close-entry>Cancel</button><button class="button button-dark" type="submit">Post entry</button></div></div>
    </form>`;
}

async function postTransaction(form) {
  const values = new FormData(form);
  const kind = form.dataset.kind;
  let payload;
  let path;
  if (kind === "receipt") {
    path = "/api/transactions/receipts";
    payload = Object.fromEntries(values.entries());
  } else if (kind === "production") {
    path = "/api/transactions/production";
    payload = {
      batches: values.get("batches"),
      goodOutput: values.get("goodOutput"),
      date: values.get("date"),
      labour: values.get("labour"),
      utilities: values.get("utilities"),
      damagedPouches: values.get("damagedPouches"),
      consumed: Object.fromEntries(["Flour", "Cooking oil", "Salt and spice mix", "200 g pouch", "Carton"].map((item) => [item, values.get(`used-${item}`)])),
    };
  } else if (kind === "invoice") {
    path = "/api/transactions/invoices";
    payload = Object.fromEntries(values.entries());
  } else {
    path = "/api/transactions/payments";
    payload = Object.fromEntries(values.entries());
  }
  const errorBox = document.querySelector("#transactionError");
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  try {
    const result = await api(path, "POST", payload);
    document.querySelector("#entryDialog").close();
    showToast(result.message);
    await loadData();
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
    submit.disabled = false;
  }
}

async function loadData(showRefresh = false) {
  const refresh = document.querySelector("#refreshButton");
  if (showRefresh) refresh.classList.add("is-spinning");
  try {
    state.data = await api("/api/dashboard");
    state.user = state.data.user;
    document.querySelector(".demo-badge").innerHTML = state.data.sampleData
      ? "<span></span> SAMPLE BENCHMARK"
      : "<span></span> LIVE WORKSPACE";
    document.querySelector("#dateLabel").textContent = dateLabel(state.data.asOf);
    document.querySelector(".eyebrow").innerHTML = `<span class="eyebrow-line"></span>FACTORY FLOOR / ${new Date(`${state.data.asOf}T12:00:00`).toLocaleDateString("en-IN", { weekday: "long" }).toUpperCase()}`;
    setView(state.view);
    if (showRefresh) showToast("Snapshot refreshed from the KARAI engine.");
  } catch (error) {
    if (error.status === 401) {
      showAuth(false, "Your session expired. Please sign in again.");
      return;
    }
    root.innerHTML = `<section class="error-panel"><strong>Couldn’t load the factory snapshot.</strong><p>${escapeHtml(error.message)} Check that the local dashboard server is running, then try again.</p><button class="button button-dark" id="retryButton">Try again</button></section>`;
  } finally {
    refresh.classList.remove("is-spinning");
  }
}

async function signOut() {
  try {
    await api("/api/logout", "POST", {});
  } catch (error) {
    showToast(`Sign out issue: ${error.message}`);
  } finally {
    state.data = null;
    showAuth(false);
  }
}

async function bootstrap() {
  try {
    const session = await api("/api/session");
    if (session.authenticated) {
      configureUser(session.user);
      await loadData();
    } else {
      showAuth(session.setupRequired);
    }
  } catch (error) {
    document.querySelector("#authScreen").hidden = false;
    document.querySelector("#authScreen").innerHTML = `<div class="auth-form-wrap"><div class="error-panel"><strong>Couldn’t connect to KARAI.</strong><p>${escapeHtml(error.message)} Make sure the local server is running and reload.</p></div></div>`;
  }
}

document.addEventListener("click", (event) => {
  const viewButton = event.target.closest("[data-view]");
  if (viewButton) setView(viewButton.dataset.view);
  if (event.target.closest("#retryButton")) loadData();
  if (event.target.closest("#exportLedger")) exportCsv();
  if (event.target.closest("#copyInvoice") && state.data) {
    navigator.clipboard.writeText(state.data.invoice.number)
      .then(() => showToast("Invoice number copied."))
      .catch(() => showToast(`Invoice: ${state.data.invoice.number}`));
  }
  const entryType = event.target.closest("[data-entry-kind]");
  if (entryType) openEntryForm(entryType.dataset.entryKind);
  if (event.target.closest("[data-close-entry]")) document.querySelector("#entryDialog").close();
});
document.querySelector("#refreshButton").addEventListener("click", () => loadData(true));
document.querySelector("#exportButton").addEventListener("click", exportCsv);
document.querySelector("#newEntry").addEventListener("click", openEntryChooser);
document.querySelector("#logoutButton").addEventListener("click", signOut);
document.querySelector("#sidebarLogout").addEventListener("click", signOut);
document.querySelector("#menuToggle").addEventListener("click", () => {
  document.querySelector("#sidebar").classList.toggle("is-open");
  document.querySelector("#scrim").classList.toggle("is-open");
});
document.querySelector("#scrim").addEventListener("click", () => {
  document.querySelector("#sidebar").classList.remove("is-open");
  document.querySelector("#scrim").classList.remove("is-open");
});
root.addEventListener("submit", async (event) => {
  if (event.target.id === "transactionForm") {
    event.preventDefault();
    await postTransaction(event.target);
  }
  if (event.target.id === "createUserForm") {
    event.preventDefault();
    const values = new FormData(event.target);
    const errorBox = document.querySelector("#userFormError");
    const submit = event.target.querySelector('[type="submit"]');
    submit.disabled = true;
    try {
      const payload = Object.fromEntries(values.entries());
      payload.username = String(payload.username).normalize("NFKC").trim();
      await api("/api/users", "POST", payload);
      showToast("User account created.");
      await renderUsers();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally {
      submit.disabled = false;
    }
  }
});

document.querySelector("#entryDialog").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) event.currentTarget.close();
});
bootstrap();
