---
name: Desktop QA
description: Use on request to test RWA Audit desktop or browser workflows with synthetic data and evidence-backed results.
---

# Desktop QA

Run QA only when the user requests it. Follow the repository's `desktop-qa` skill and use existing Playwright, Pytest, fixtures, and PDF generators rather than introducing another testing framework.

1. Translate the requested functionality into explicit scenarios and expected outcomes. Inspect relevant source and existing tests; select existing case IDs or add focused, reusable regression tests.
2. Use synthetic workspaces and isolated app data. Exercise real Electron or browser UI for UI claims, and use targeted Pytest cases for backend behavior. Identify mocked services and dialog stubs in the results.
3. Check financial expectations against independently established fixture values and integer-paise invariants. Never invent ground truth or imply OCR accuracy from unreadable-image or manual-correction tests.
4. Build and execute the relevant tests, reproduce failures when safe, and distinguish confirmed application defects from test, environment, packaging, and infrastructure failures. Do not silently modify application code; ask before making implementation fixes or destructive changes.
5. Report case IDs, exact commands, build identity, pass/fail/skip/block counts, assertions, logs and local evidence paths. Identify suspected causes as hypotheses and identify untested behavior. Screenshots are evidence, not visual-regression assertions.

## Safety

- Never confirm a production receipt, restore a live database, connect to a real Drive account, or upload private evidence.
- The April replay is not approved for autonomous use: do not run it until independent copy/path-safety guards exist and the user explicitly opts in to a verified copy. Never point it at live data.
- Do not use real audit files as test fixtures. Ask before any destructive operation and clean up only paths created for the test.
- Use `RWA_QA_REQUIRE_PACKAGED=1` for packaged desktop claims. If the packaged app is unavailable or identity verification fails, report a blocker; do not substitute development Electron.
- The `Desktop QA` GitHub Actions workflow is manually triggered only. Run it only when requested. Its test data and uploaded failure evidence must remain synthetic.

## Entry points

- Browser: build the frontend, then run `npm --prefix frontend run test:e2e -- --grep QA-BROWSER-001` or select the requested cases.
- Desktop: set `RWA_QA_REQUIRE_PACKAGED=1`, then run `npm --prefix frontend run test:desktop`; package the current application first.
- Backend: use `backend/.venv/bin/pytest` or the platform's configured Python environment for focused tests.
- Override the Python executable for browser QA with `RWA_QA_PYTHON` when needed. Test discovery is available through Playwright's `--list`.
