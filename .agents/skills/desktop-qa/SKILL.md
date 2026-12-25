---
name: desktop-qa
description: Use when testing or investigating an Electron desktop workflow in this repository, including UI regression tests, Python backend behavior, and desktop QA reports.
---

# Desktop QA

Act as a QA engineer for the Electron application and its Python sidecar. Turn the requested functionality into repeatable tests, exercise the real desktop UI, and report only outcomes supported by evidence.

## Workflow

1. Clarify the expected behavior and acceptance criteria when they cannot be established from the request or source. Inspect the relevant UI, API, backend, and existing tests before choosing scenarios.
2. Identify the main workflow, relevant failure and boundary cases, and observable results. Reuse existing regression coverage where appropriate; add focused tests for gaps.
3. Use the existing Electron setup in `frontend/e2e/electron-desktop.spec.ts` and `frontend/playwright.electron.config.ts`. The launch and isolation setup is currently inline in the spec, not a separate fixture. Reuse or extract it consistently when needed. The configuration currently matches only `electron-desktop.spec.ts`; ensure any new test is actually selected, and verify discovery with Playwright's `--list`.
4. Interact with the actual Electron window through Playwright: use accessible locators and user actions, then assert observable outcomes. A stubbed native dialog is acceptable when necessary to automate an OS dialog; disclose the stub and still exercise the application's UI and IPC. Do not substitute API calls, mocked UI, or browser-only tests for desktop UI interactions.
5. Use isolated synthetic workspaces and app data. Never use the user's real audit data, confirm production receipts, restore a live database, connect to live Drive, or upload private evidence. The April replay is blocked for autonomous use until copy/path safeguards exist and the user opts in to a verified copy. Ask permission before destructive operations; clean up only paths created for the test.
6. Preserve useful regression tests in the existing test suite. Tests and their necessary test-only setup may be changed for the requested QA task; do not silently change application code. Ask before changing application behavior or implementation.
7. Build and run the smallest relevant desktop tests, and run targeted Pytest cases when backend verification is needed. Set `RWA_QA_REQUIRE_PACKAGED=1` for packaged-app claims; this rejects development fallback and records executable identity. Verify the packaged build is current. Browser cases use `frontend/e2e/qa-fixture.ts`; select them by case ID.
8. Investigate failures using assertions, logs, screenshots, traces, and relevant source. Distinguish an application defect from a test or infrastructure failure; mark inconclusive causes as hypotheses. Do not hide failures or claim a test passed when it was skipped, blocked, or not run.

## Commands

Run from the repository root:

```bash
npm --prefix frontend run build
npm --prefix frontend run test:desktop -- --list
npm --prefix frontend run test:desktop
backend/.venv/bin/pytest backend/tests/<test_file>.py -v
```

Use Playwright's test-name filter or a specific Pytest node ID for focused execution. Check dependencies and the configured launch prerequisites; report missing tooling or launch failures instead of substituting a different test environment without disclosure.

## Report

Provide a concise QA report containing:

- Scope, scenarios, and build or executable tested.
- Commands and results, including passed, failed, skipped, and blocked tests.
- Evidence for each finding: assertion, relevant output or artifact, and source or test location.
- Defects separately from infrastructure or test failures, with likely causes clearly marked as confirmed or suspected.
- Regression tests added or updated, remaining limitations, and any tests not run.
