# Owner Licence Workflow Design

## Confirmed goal

The owner runs an issuance workflow when a customer requests a key, provides the
key offline, and the customer applies it in their existing setup. No generation
UI is added to the customer application. The earlier separate browser-form
approach is superseded by the owner's preference for a Git workflow.

## Trust boundary and execution

The app repository is public. Prepare a manual GitHub Actions workflow for a
separate **private, owner-only repository**, using a dedicated self-hosted runner.
Do not register the signing runner against the public app repository.

Only the repository owner on its default branch may issue. Enforce this both
in the job condition and before executing the signing step. Use a pinned checkout
of that private repository's reviewed source. Never run untrusted contributions
or other repositories' jobs on the signing machine.

Real signing also requires a manual-dispatch event; pushes must never issue keys.
A separate public-only hosted validation job runs the existing focused tests with
synthetic signers on relevant pushes or manual dispatch. Requested society/FY
inputs are used for manual validation; push validation uses reference fixtures.
The validation job skips private owner repositories, where the minimal copied
sources need no test tooling. Feature-branch push validation leaves main and
installer-release automation untouched.

The original Ed25519 PEM stays outside the checkout on the owner machine;
`RWA_LICENCE_PRIVATE_KEY_FILE` points to it. A protected local directory,
`RWA_LICENCE_OUTPUT_DIR`, receives `<run-id>-<attempt>.txt`. No signing key or
generated licence is printed, uploaded as an artifact, or stored in GitHub
Secrets. The owner retrieves the file locally and delivers it offline.

The workflow deliberately cannot issue from the public app repository. It must
be copied, with the minimal reviewed issuer sources, to a private owner repository.
Provisioning that repository/runner and supplying the original private key are
owner setup, not automatic changes to the user's account or machine.

## Signing and compatibility

Reuse the existing offline Ed25519 payload, society normalization, fiscal-year
validation, and verifier. Reject empty/invalid identity and unusable PEM files.
Verify against the embedded public key before reporting success; ignore
development verification-key overrides. Never create or rotate keys automatically.

Existing customer installations need no reinstall, re-import, or data migration
when they embed the same public key. A different historical installer key needs
its matching original signer. Activation and DRAFT export behavior remain unchanged.

## Output and portability

Add optional `--output-file` to the existing owner CLI; retain stdout output for
local offline CLI use. File mode keeps licences out of workflow logs. Refuse
repository-resident output and existing destinations; do not overwrite originals.
Create new files with owner-only POSIX permissions. Windows requires a private
output-folder ACL belonging to the runner account.

Use Python 3.11-3.13 and the existing cryptography dependency. A Mac or Windows
owner runner can execute the Python workflow; actual Windows runner execution
is not available on the current Mac. No frontend build or installer release is needed.

## Verification

Test synthetic signing, wrong-key rejection despite override, malformed/encrypted/
wrong-type keys, protected file output, overwrite/repository refusal, and exact
workflow step execution under authorized and unauthorized metadata. Apply an
issued synthetic licence to an imported workspace without migration.
Parse the workflow YAML and preserve existing licensing tests.

No real private key, private owner-account provisioning, or production signing
dispatch is performed. The owner's later request permits committing/publishing
the implementation and testing public synthetic CI on the feature branch.
