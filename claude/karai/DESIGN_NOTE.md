# KARAI — Design Note (Industrial Editorial)
Palette: Midnight #101418, Charcoal #191F23, Ivory #F2EFE7, Copper #BC784D, Turmeric #D5A63D, Sage #879B80, Alert #C65B4B.
Surfaces: dark/industrial for Production + Inventory; ivory/editorial for Audit + Finance; Command Center mixes both.
Type: display serif-grotesque (Fraunces / Space Grotesk) for headings, Inter for UI, `font-variant-numeric: tabular-nums` on all quantities/money.
Layout: asymmetric 12-col grids, hairline (1px) borders, grain texture, NO card-on-card repetition; each screen has its own composition
(Production Studio = horizontal flow raw -> BOM -> yield -> FG; Inventory Observatory = level gauges + ledger timeline; Audit Room = dense report tables).
Motion (Framer Motion): 200-500 ms, stagger on entry, counters, flow-line stroke animation; springs only for approve/reject; all gated by `useReducedMotion()`.
