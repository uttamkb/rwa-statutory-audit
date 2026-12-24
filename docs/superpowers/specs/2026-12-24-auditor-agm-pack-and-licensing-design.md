# Short Design: Auditor & AGM Pack, Per-Society Licence, Branding

**Date:** 2026-12-24 · **Size:** Project, built in one plan of six tasks

## 1. Intent and why
Karnataka apartment committees will buy Sanvi themselves. Today it proves spending matches bank and bills (the expense half). A committee needs a pack its auditor can sign and the general body can read: income side, receipts and payments, income and expenditure, closing balance, and a sign-off page. Revenue model (chosen by the owner, option B): import, linking and reconciliation stay free; the year-end pack is paid once per society per financial year. Unlicensed packs are watermarked DRAFT.

## 2. Goals, non-goals, anti-goals
- **Goals:** classify bank credits into income categories (auto, manager can override); Receipts & Payments and Income & Expenditure statements with closing balances; sign-off page with signature blocks and a pack fingerprint; offline signed licence key tied to society name + FY; DRAFT watermark when unlicensed; copyright, owner name and support email (Uttam Kumar Barik, uttamkb@gmail.com) in app footer, About endpoint, installer metadata and every exported report.
- **Non-goals:** budget-vs-actual (no budget input yet); per-flat dues/arrears; accrual accounting; hosted service; payment gateway and download page; encoding Karnataka statutory deadlines or thresholds (unverified; Registrar/auditor must confirm).
- **Anti-goals:** the free path must never be crippled (import, link, reconcile, export of the existing audit pack keep working); a licence problem must never delete or hide data; no network call is needed to validate a licence.

## 3. Approaches considered
- **A** Annual licence locks the whole app. Rejected: committee cannot see value before paying.
- **B (chosen)** Free workflow, paid year-end pack, DRAFT watermark without a key.
- **C** Hosted subscription. Rejected: full rewrite and custody of every society's bank data.

## 4. Decisions
- Statements are on a **receipts-and-payments (cash) basis**, labelled as such. The expenditure side comes from the expense register, the receipts side from bank credits, so the statement exposes a **reconciling difference** against the bank closing balance instead of hiding it.
- Credit categories: MAINTENANCE, INTEREST, CORPUS_FUND, REFUND, TRANSFER (own-account, excluded from income), OTHER. Default for an unrecognised operating-account credit is MAINTENANCE (my call: most credits are member payments); overrides are content-keyed like existing overrides.
- Licence: Ed25519 signature over `{society, fy}`; public key embedded in the app; private key stays with the owner outside the repo. Bypassable by someone who patches the binary; accepted.
- Legal context (Karnataka Apartment Ownership Act 1972 or Societies Registration Act 1960; 2026 Act commencement unconfirmed) only appears as a note that formats follow the common core.
