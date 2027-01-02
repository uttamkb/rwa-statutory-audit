# Owner-only licence issuance

Customers only **apply** a supplied licence in the existing app. Generation is
an owner operation, not an application screen or installer/release action.

## One-time GitHub setup

The app repository is **public**. Do not place the signing private key there,
publish generated licences in its artifacts/logs, or register a signing runner
against it. The supplied [manual workflow](../.github/workflows/issue-licence.yml)
deliberately refuses issuance from public repositories.

The same workflow runs **synthetic-key validation** on relevant pushes in the
public repository. It never uses your original signing key or produces a usable
customer licence. Real issuance stays manual-only and private-only. The validation
job is skipped in the minimal private owner repository.

1. Create a separate **private repository owned only by you**. Copy these reviewed
   files into it, preserving paths, and commit them to its default branch:
   - [.github/workflows/issue-licence.yml](../.github/workflows/issue-licence.yml)
   - [scripts/issue_licence.py](../scripts/issue_licence.py)
   - [backend/rwa_audit/__init__.py](../backend/rwa_audit/__init__.py)
   - [backend/rwa_audit/licensing.py](../backend/rwa_audit/licensing.py)
   - [backend/rwa_audit/fiscal_year.py](../backend/rwa_audit/fiscal_year.py)
2. In that private repository, open **Settings > Actions > Runners > New
   self-hosted runner**. Configure a dedicated owner machine and add the custom
   label **licence-owner**. Do not run public/fork/untrusted jobs on this machine.
3. Make Python **3.11-3.13** with `cryptography>=42` available as `python` in the
   runner process's PATH. A separate virtualenv outside the checkout is suitable.
   Keep that environment active when launching the runner, or configure its
   service environment explicitly.
4. Set these variables on the **runner process/service**, not in GitHub Secrets:
   - `RWA_LICENCE_PRIVATE_KEY_FILE`: absolute path to your original unencrypted
     Ed25519 PEM, outside the repository.
   - `RWA_LICENCE_OUTPUT_DIR`: absolute path to a private local output folder,
     outside the repository.
   On macOS/Linux restrict the folder/key to the owner account. On Windows use
   an NTFS ACL allowing only the owner runner account to read them.

Never put a private key, generated licence, or runner registration token into
Git. The owner repository contains only code and the non-secret verification key.
Do not invite untrusted collaborators or approve unreviewed changes there.

## Each customer request

1. Ask for the **society name** and **financial year** shown in the customer's
   existing workspace.
2. In your **private owner repository**, open **Actions > Owner Licence Issuance
   (private repository only) > Run workflow**. Select the default branch and
   enter the two requested values.
3. Keep the owner runner online. When the job succeeds, retrieve
   `<run-id>-<attempt>.txt` from `RWA_LICENCE_OUTPUT_DIR` on that machine. The run
   ID is in the Actions run URL; reruns have a new attempt number.
4. Send the file's licence text offline. Never send the PEM.
5. The customer pastes the text into **Export Pack > Auditor & AGM Pack > Apply
   key**, then regenerates exports. No reinstall, re-import, migration, or
   internet access is needed to activate or validate it.

GitHub orchestrates the job and therefore requires connectivity during issuance.
The signing key and generated licence stay local; neither is uploaded or printed.
The two society/FY inputs are visible in the private repository's run metadata.

Public manual validation uses the supplied society/FY inputs with synthetic keys.
Push validation uses test fixtures, including the requested Phase1 association;
it does not issue a production key. A manual workflow must first exist on a
repository's default branch to be dispatched; feature branches can be tested
through the push-triggered validation without changing main.

## Compatibility and recovery

The original private key must match the public key embedded in the customer's
installer. Issuance verifies against the current source's embedded public key
and refuses a mismatch, even if a development override is set.

Do not generate a replacement signing key when the original is missing: it will
not license existing installers. Recover the original securely. An intentional
key rotation requires a separate compatibility/release decision.

Existing output files are never overwritten. A failed job reports the problem;
correct the configuration and rerun, producing a new attempt filename.

## Completely offline fallback

With an existing backend virtualenv, run locally:

```bash
backend/.venv/bin/python scripts/issue_licence.py \
  --society "Your Society Name" --fy "FY 2026-27" \
  --key-file ~/.sanvi/licence_private.pem \
  --output-file ~/.sanvi/licences/request-001.txt
```

On Windows use `backend\.venv\Scripts\python.exe` and Windows paths. Without
`--output-file`, the local CLI prints the licence for manual copying; do not use
that stdout mode in GitHub workflows.
