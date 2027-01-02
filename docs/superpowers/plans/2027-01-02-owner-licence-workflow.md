# Owner Licence Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare manual owner-only GitHub issuance with offline local delivery and no customer generation UI.

**Architecture:** Keep the existing CLI/signature contract and add protected file output. A private-repository-only workflow calls it on a dedicated owner runner; no secrets or licences leave that runner.

**Tech Stack:** Python 3.11-3.13, existing cryptography/pytest, PyYAML for workflow tests, GitHub Actions.

**Spec:** [Owner Licence Workflow Design](../specs/2027-01-02-owner-licence-workflow-design.md)

## Global Constraints

- Only the repository owner on its default branch may issue.
- Do not register the signing runner against the public app repository.
- The workflow never prints signing keys or licences, uploads them as artifacts, or stores them in GitHub Secrets.
- Never create or rotate keys automatically.
- Refuse repository-resident output and existing destinations.
- Activation and DRAFT export behavior remain unchanged.
- No real private key, private account provisioning, or production signing dispatch is performed.

## Review Focus

- A mismatched signer must not yield success despite development overrides.
- Output must not overwrite an original or leak into logs/checkout.
- Public, non-owner, or unreviewed-branch execution must fail before signing.
- Customer identity must be passed as data, not interpolated into executable code.
- Existing installations must activate without re-import or migration.

---

### Task 1: Installer-compatible CLI and private file output

**Files:** Modify `scripts/issue_licence.py`; test `backend/tests/test_licence_issuer.py`.

**Interfaces:**
- Consumes: existing `rwa_audit.licensing` and `FiscalYear`.
- Produces: `issue_for_installer(bytes, str, str) -> str`; CLI `--output-file PATH` returns 0 on exclusive owner-only file creation, 2 on actionable failure.

- [x] Retain tested signature/identity/key validation and existing-workspace activation.
- [x] Add failing file-output tests: verified key, no stdout key/PEM, owner-only permissions, original preservation, existing destination and repository refusal.
- [x] Run `backend/.venv/bin/pytest backend/tests/test_licence_issuer.py -k 'writes_private_output or workflow' --maxfail=2 --tb=short -q`; confirm missing output flag/workflow fails.
- [x] Implement guarded exclusive output; preserve default local stdout issuance.
- [x] Run new issuer tests with `backend/tests/test_licensing.py`; require all passing.

### Task 2: Private owner workflow and setup guide

**Files:** Create `.github/workflows/issue-licence.yml` and `docs/LICENCE_OWNER_WORKFLOW.md`; modify `backend/pyproject.toml`, `backend/tests/test_licence_issuer.py`, and `docs/USER_PLAYBOOK.md`.

**Interfaces:**
- Consumes: CLI from Task 1.
- Produces: manual workflow inputs `society_name`, `financial_year`; dedicated `[self-hosted, licence-owner]` job; local `<run-id>-<attempt>.txt`.
- Runner configuration: Python/cryptography in PATH, `RWA_LICENCE_PRIVATE_KEY_FILE`, `RWA_LICENCE_OUTPUT_DIR`.

- [x] Add failing tests parsing YAML and executing its exact Python step under owner/private/default-branch metadata and each denied condition.
- [x] Declare the available PyYAML test dependency so CI can run those tests.
- [x] Implement manual/private-owner guards, pinned checkout, environment-bound input data, local output, and explicit missing-configuration errors.
- [x] Document copying the minimal issuer sources into a private owner repository, runner setup, local retrieval, and customer activation. Remove superseded browser utility/files.
- [x] Run `backend/.venv/bin/pytest backend/tests/test_licence_issuer.py backend/tests/test_licensing.py -q`.
- [x] Self-review the workflow and CLI, check formatting, preserve unrelated worktree changes, and report that actual dispatch requires owner provisioning.

### Task 3: Commit and verify on GitHub

**Files:** Modify the workflow and focused issuer tests; update the owner guide.

**Interfaces:** Public-only `validate` job runs synthetic tests; private `issue`
job additionally requires `workflow_dispatch`. No real key is available to hosted CI.

- [x] Add a requested-society roundtrip case and a failing push-event rejection regression.
- [x] Add public hosted validation and retain manual-only private signing guards.
Run focused tests and check the staged scope, excluding unrelated QA outputs.
Publishing uses the existing feature branch without force, with the required
co-author trailer. After publishing, inspect the matching GitHub push run,
requested-name test, and intentional signing skip; leave main unchanged.
Live execution evidence is recorded outside this implementation plan.
