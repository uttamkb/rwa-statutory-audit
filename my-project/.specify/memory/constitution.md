<!--
Sync Impact Report
- Version change: unratified template scaffold -> 1.0.0 (initial adoption)
- Modified principles: five template placeholders replaced with project principles
- Added sections: Technical Quality Standards; Development Workflow
- Removed sections: none
- Follow-up TODOs: none
-->

# Sanvi RWA Statutory Audit Constitution

## Core Principles

### I. Correctness and Code Quality
Code MUST preserve the application's documented behavior and domain invariants.
Monetary values MUST use integer paise and the shared exact-currency helpers; binary
floating-point arithmetic MUST NOT be used for audit calculations. Bank transaction
imports MUST validate running balances, and re-imports MUST remain idempotent.
Changes MUST be narrowly scoped, typed where the language supports it, and consistent
with established project patterns. Errors MUST be surfaced clearly rather than hidden
by broad catches or success-shaped fallbacks.

### II. Tests Verify Behavior
Behavior changes and bug fixes MUST include focused tests that fail when the behavior
is missing or broken. Tests MUST exercise observable outcomes and relevant edge cases,
not merely repeat implementation details. Parser, persistence, API-contract, and
cross-layer changes MUST be covered at the narrowest meaningful integration boundary.
Tests MUST use isolated data and MUST NOT modify original audit source files.

### III. Maintainability by Design
Code MUST make responsibilities and data flow clear, reuse existing helpers, and
avoid needless abstraction, duplication, and configuration. Public API or persisted
data changes MUST update their directly coupled models, clients, migrations, and
documentation. Non-obvious constraints MUST be documented where they are enforced;
comments MUST explain why, not restate what the code does.

### IV. Safe Data and Compatibility
Original statements, registers, bills, and receipts MUST be treated as read-only
inputs. Persistent changes MUST preserve existing records and idempotency guarantees;
database migrations MUST be repeatable and safe for existing workspaces. Changes
crossing the Python API, React client, or Electron bridge MUST preserve their
established contracts or update all affected callers and tests together.

### V. Simplicity and Explicit Trade-offs
Implementations MUST choose the simplest approach that fully meets the requirement.
Complexity, dependencies, and behavior changes MUST be justified by concrete needs.
When a requirement conflicts with an existing invariant or compatibility guarantee,
the conflict and its resolution MUST be explicit in the change and its tests.

## Technical Quality Standards

The application consists of a Python 3.11+ FastAPI/SQLite backend, a React 18 and
TypeScript frontend, and an Electron desktop shell. Changes MUST follow the existing
component boundaries and keep browser-facing Node capabilities behind the desktop
bridge. SQLite mutations MUST use the shared database lock in API handlers and commit
intentionally. Currency conversion and formatting MUST use the authoritative helpers
in `backend/rwa_audit/money.py`.

## Development Workflow

Before changing code, inspect the relevant implementation, callers, and tests. Add or
update focused tests alongside behavior changes. Run the smallest relevant test or
build command, then run broader backend, frontend, or end-to-end checks when the
change affects multiple layers or release behavior. A change MUST NOT be considered
verified if its relevant checks have not passed; any unavailable or failing check
MUST be reported with the reason.

Changes MUST be reviewed for correctness, regression risk, data safety, and
maintainability. Documentation MUST be updated when user-visible behavior,
development workflows, or supported contracts change. Unrelated existing work MUST
be preserved.

## Governance

This constitution governs implementation and review decisions for the Sanvi RWA
Statutory Audit project. Every change MUST comply with these principles or document
why an exception is necessary and how its risks are contained. Amendments MUST be
reviewed with the same care as code changes and MUST update the version and amendment
date.

Constitution versions use semantic versioning: MAJOR for incompatible changes to
principles or governance, MINOR for new principles or materially expanded
requirements, and PATCH for clarifications that do not change obligations. Reviews
and release checks MUST verify compliance with the constitution and relevant tests.

**Version**: 1.0.0 | **Ratified**: 2026-12-23 | **Last Amended**: 2026-12-23
