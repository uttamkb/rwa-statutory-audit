## Short Design: Google Drive Restore Confirmation

**Date:** 2026-12-24
**Size:** Small change
**Surface:** Operate

### Intent and why
Replace the inline restore prompt with a focused confirmation dialog so users understand which backup they are restoring and what the database replacement affects.

### Goals
- Open a modal from "Restore Latest DB from Drive".
- Identify the society, financial year, Drive folder, and latest successful backup timestamp.
- Explain that the app database will be replaced and that the current database will be kept as a local pre-restore backup.
- Preserve keyboard-safe cancel/confirm behavior and restore focus after the dialog closes.
- Keep existing restore API, integrity verification, and backup behavior unchanged.

### Non-goals
- Changing restore or download logic.
- Adding backup preview/download.
- Changing OAuth or sync setup.
- Adding workspace reconciliation after restore.

### Approaches considered
- **A. Inline confirmation (rejected):** stays in the card but gives too little consequence context and weak focus separation.
- **B. Modal dialog (chosen):** isolates the high-stakes decision, provides a clear summary, and preserves the surrounding page.
- **C. Dedicated page (rejected):** adds navigation and implementation cost without proportionate benefit.

### Decisions
- Use a native React modal with `role="dialog"`, `aria-modal="true"`, a descriptive label, and a visible Cancel action.
- The dialog is triggered only by the existing enabled restore button.
- Confirm text is "Restore Latest DB".
- Cancel text is "Cancel".
- Escape and backdrop click close the dialog without restoring.
- Backup timestamp comes from the latest successful sync row.
- If no successful backup exists, show "No successful backup timestamp available" instead of a fabricated date.
- Society and FY come from the status payload; the Drive folder comes from the existing status field.
- The scope summary is a label only: "Latest SQLite audit database" and "Current local database retained automatically".

### Constraints
- Operate-mode hierarchy: restrained, scanable, single decision.
- No factual copy or claim changes outside the restore decision.
- Existing status and restore loading/error behavior remain intact.
