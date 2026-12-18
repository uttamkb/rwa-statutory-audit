# RWA Statutory Audit — Product Launch & Demo Film Spec

GOAL:    An Indian RWA treasurer or society manager watches 30 seconds and immediately trusts that every bank rupee, missed expense, receipt voucher, CA Audit Pack, and Google Drive backup is handled locally on their laptop with ₹0.00 variance and ₹0 cloud cost.
OUTPUT:  HyperFrames, 1920 x 1080, 30 fps
TIME:    30.0 s x 30 fps = 900 frames (5 scenes + end card, no music bed — silent local render per sound.md §3 when HeyGen auth & local MusicGen are not signed in/installed)
LOOK:    Medium — Crisp Statutory Ledger & Real Desktop Workbench:
         - Ground: warm architectural stone `#F1F5F9` (scenes 1, 2, 4, 5) shifting via colour-flood transition to deep ledger slate `#0F172A` on the tension/reveal & closing lockup; zero black voids, zero neon glows, zero purple/mesh gradients.
         - Ink: `#0F172A` primary ink on light ground (`#F8FAFC` on `#0F172A`), `#334155` secondary ink.
         - One meaningful accent: Statutory Verified Emerald `#047857` (on light) / `#10B981` (on dark) used strictly on verified ₹0.00 proofs, matched voucher codes, and the closing brand mark; Rose `#BE123C` appears only inside real product exception states (`₹4,250.50 Unrecorded`).
         - Display & UI Face: `Outfit` (700/800, 64–88 px headlines, -0.025em tracking; 30–36 px supporting copy, >= 28 px everywhere).
         - Accounting / Figures Face: `IBM Plex Mono` (600/700, 30–56 px tabular numerals for ₹ amounts, account numbers, and `VCH-2026-06-001`).
         - Elevation: real product browser/desktop window stage (`1480 x 840 px`, 16 px radius, `1px solid #CBD5E1`, contact shadow `0 28px 60px rgba(15, 23, 42, 0.18)`), occupying > 75% of the frame width (hero > 40% rule).
OBJECTS: 1. Real RWA Statutory Audit Desktop App window (exact captured screens + live MP4 walkthrough from the shipped Electron/FastAPI app — zero invented buttons).
         2. Real Indian RWA proof artifacts: Operating (`004701099001`) & Corpus (`004701099002`) `Verified ₹0.00` tie-out cards, `Fund Separation` & `Approval Control` findings, `Aqua Water Tankers` `₹4,250.50` receipt invoice (`VCH-2026-06-001`), 8-tab CA Audit Pack export, and `0600` Society Google Drive Backup vault.
         3. Oversized deterministic pointer cursor (54 px, 5% of frame height) entering from off-frame to trigger real UI state transitions on the click frame.
MOTION:  - Arrivals: `expo.out` / `power4.out` (0.38–0.48 s, word/line blur `8px -> 0px`, opacity `0 -> 1`, then dead still while read).
         - Camera punch-ins / focus zooms (`ui-focus-zoom` pattern): `power2.inOut` (0.50 s) zooming 1.0x -> 1.68x onto the active proof region inside the real UI, holding 1.8–2.4 s while read, then pulling back or match-cutting on click.
         - Transitions (4 distinct causal transitions across 6 scenes):
           1. Scene 1 -> 2 (t=4.5s): Object-becomes-world — the emerald `₹0.00 Variance` ledger card expands into the full Desktop App Stage.
           2. Scene 2 -> 3 (t=11.0s): Match-cut punch-in on cursor click from `Apr 2026 Controls` into `2. Log Expense` to fix the missing `₹4,250.50` June bank outflow.
           3. Scene 3 -> 4 (t=18.5s): Whip-pan horizontal strip (`0.28 s`, `power3.inOut`) carrying the newly badged `VCH-2026-06-001` expense directly into `Jun 2026 Complete · 0 Unrecorded (₹0.00)`.
           4. Scene 4 -> 5 (t=24.5s): Colour-flood ground shift (`#F1F5F9 -> #0F172A` in `0.42 s power2.inOut`) framing the 8-tab Audit Pack + Society Google Drive Backup & performed Brand Lockup.
SHOTS:
  - Shot 1 [0–135f | 0.0–4.5s]: Hook & Tension — On `#0F172A` slate, headline blurs in word-by-word (`Outfit` 76px): "Every society bank rupee." -> second line lands: "Tracked, vouched & CA-ready." Emerald ledger proof bar wipes open (`₹0.00 Running-Balance Variance · Zero Cloud Cost`) and expands at 4.1s into the workspace ground.
  - Shot 2 [135–330f | 4.5–11.0s]: Establish Workspace & Isolate Controls — Real `Workspace` screen settles in desktop chrome (`browser-device-stage`), camera punches in (`1.55x`) on `Balances Verified & 3 Month(s) Reconciled`, then swaps on cursor click to `Apr 2026 Audit Controls` isolating `[High] Fund Separation — ₹8,500.00` & `[High] Approval Control — ₹50,000.00` with lower-third caption (`lt-clean-bar` style, >= 30px).
  - Shot 3 [330–555f | 11.0–18.5s]: Live Action — Spot Missing ₹4,250.50 & Log Expense with Receipt — Real `2. Log Expense` screen enters; camera pushes (`1.58x`) onto `Recorded Expenses (1)` as cursor clicks `Save Expense` -> `Aqua Water Tankers · ₹4,250.50 · VCH-2026-06-001` & emerald `Expense_tracker_FY_2026-27_AppExport.xlsx` banner land crisp and readable.
  - Shot 4 [555–735f | 18.5–24.5s]: Payoff — Whip-pan to `Jun 2026 Monthly Audit`: `0 Unrecorded (₹0.00)` + `AQUA WATER TANKERS` `PAID & VERIFIED` invoice linked side-by-side (`1.45x` focus zoom onto the matched row + linked invoice), then swaps at 21.8s to `4. Export Pack` showing the 8-tab Statutory Audit Pack & Management-Letter Report.
  - Shot 5 [735–900f | 24.5–30.0s]: Claim & End Card — Quick 2.3s proof of `5. Drive Backup` (`Folder ID Saved · 0600 Local OAuth`), then at 26.8s colour-floods to `#0F172A` centered Brand Lockup (`logo-brand-close` pattern): emerald check seal fills on click, `RWA Statutory Audit` wordmark cascades in (`80px`), subtitle `Offline Desktop Engine for Indian Housing Societies · macOS & Windows` (`32px`) holds dead still for 2.4s until 30.0s.
BANNED:  Black void with tiny floating UI; neon/bloom/glow/particles; purple or blue mesh gradients; glassmorphism cards; eyebrow kickers above headings (`01 / FEATURE`); text < 28px; drifting/breathing titles after landing; 3-card KPI feature grids; title over dimmed screenshot; corner-docked logo; overused generic fonts (`Inter`, `Roboto`, `Space Grotesk`, `Plus Jakarta Sans`, `Fraunces`, `Geist`, `Arial`).
QA:      - f15 (0.5s): First frame non-empty; headline crisp >= 72px on `#0F172A`, high contrast.
         - f195 (6.5s): Real Workspace verified screen inside desktop stage, zoomed clearly on verified accounts.
         - f285 (9.5s): Real April Audit Controls screen readable (`Fund Separation`, `Approval Control`).
         - f450 (15.0s): Real Daily Expense Logger screen zoomed on `Aqua Water Tankers · ₹4,250.50 · VCH-2026-06-001`.
         - f600 (20.0s): Real June Auto-Reconciled workbench with `0 Unrecorded (₹0.00)` and right-hand `AQUA WATER TANKERS` invoice.
         - f690 (23.0s): Real 8-tab Consolidated Statutory Audit Pack & Management-Letter Report preview.
         - f780 (26.0s): Real Society Google Drive Backup (`Folder ID Saved`).
         - f855 (28.5s): Final centered Brand Lockup held dead still inside 80% title-safe box.
