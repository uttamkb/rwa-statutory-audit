import React, { useEffect, useRef, useState } from "react";
import { ProcessingButton } from "./ProcessingButton";
import {
  AuditApiClient, formatDisplayDate, formatInrFromPaise, formatMonthLabel,
  type CardDecisionAction, type CardMonth,
} from "../api/client";

interface Props {
  api: AuditApiClient;
  societyId: number;
  monthKey: string;
  onChanged?: () => Promise<void>;
}

const receiptLabels = {
  auto_verified: "Automatically verified",
  human_verified: "Verified by auditor",
  suggested: "Receipt suggested",
  unlinked: "Receipt missing",
  stale: "Receipt evidence stale",
};

function amount(value: number | null): string {
  return value == null ? "Unknown" : formatInrFromPaise(value);
}

export const CardReconciliation: React.FC<Props> = ({ api, societyId, monthKey, onChanged }) => {
  const [data, setData] = useState<CardMonth | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [expenseId, setExpenseId] = useState("");
  const [selectedLines, setSelectedLines] = useState<number[]>([]);
  const [receiptSelections, setReceiptSelections] = useState<Record<number, string>>({});
  const [paymentSelections, setPaymentSelections] = useState<Record<number, string>>({});
  const [asOf, setAsOf] = useState("");
  const scope = useRef("");
  scope.current = `${societyId}:${monthKey}`;

  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    setLoading(true);
    setSelectedLines([]);
    setExpenseId("");
    api.getCardReconciliation(societyId, monthKey)
      .then((result) => { if (active) setData(result); })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load card evidence.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [api, societyId, monthKey]);

  async function decide(action: CardDecisionAction, targetId: number, linkedIds: number[] = [], decisionNote = note) {
    const requestScope = `${societyId}:${monthKey}`;
    setBusy(true);
    setError("");
    try {
      const result = await api.setCardDecision(societyId, {
        month_key: monthKey, action, target_id: targetId, linked_ids: linkedIds, note: decisionNote,
      });
      if (scope.current === requestScope) {
        setData(result);
        setSelectedLines([]);
        if (onChanged) {
          try {
            await onChanged();
          } catch {
            setError("Decision saved, but the audit summary could not be refreshed.");
          }
        }
      }
    } catch (err: unknown) {
      if (scope.current === requestScope) setError(err instanceof Error ? err.message : "Could not save this decision.");
    } finally {
      if (scope.current === requestScope) setBusy(false);
    }
  }

  if (loading) return <p role="status" className="p-4 text-sm text-slate-600">Loading card evidence...</p>;
  if (!data) return <p role="alert" className="p-4 text-sm text-red-700">{error || "Card evidence is unavailable."}</p>;

  return (
    <section aria-labelledby="card-reconciliation-title" className="space-y-5">
      <header className="space-y-1">
        <h3 id="card-reconciliation-title" className="font-bold text-slate-900">Credit card reconciliation</h3>
        <p className="text-sm text-slate-600">Review statement cycles, individual receipts and bank settlements separately. Proposed allocations do not change the tracker.</p>
      </header>
      {error && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      <div>
        <label htmlFor="card-review-note" className="block text-sm font-medium text-slate-800">Review note</label>
        <input id="card-review-note" value={note} onChange={(event) => setNote(event.target.value)}
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm" placeholder="Evidence or reason for this decision" />
      </div>
      <section aria-labelledby="card-statements-title" className="space-y-3">
        <h4 id="card-statements-title" className="font-semibold text-slate-900">Statement cycles</h4>
        {data.statements.length === 0 && <p className="text-sm text-slate-600">No statement evidence for this month. A missing statement is not proof of non-payment.</p>}
        {data.statements.map((statement) => (
          <div key={statement.id} className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
            <div className="flex flex-wrap justify-between gap-2">
              <strong>{statement.period_start && statement.period_end
                ? `${formatDisplayDate(statement.period_start)} – ${formatDisplayDate(statement.period_end)}`
                : "Statement period unknown"}</strong>
              <span>Balance: {statement.balance_status} · Settlement: {statement.settlement_status}</span>
            </div>
            <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
              <div><dt className="text-slate-600">Opening</dt><dd className="font-medium tabular-nums">{amount(statement.opening_paise)}</dd></div>
              <div><dt className="text-slate-600">Purchases and fees</dt><dd className="font-medium tabular-nums">{amount(statement.purchases_paise)}</dd></div>
              <div><dt className="text-slate-600">Payments and credits</dt><dd className="font-medium tabular-nums">{amount(statement.payments_credits_paise)}</dd></div>
              <div><dt className="text-slate-600">Statement due</dt><dd className="font-medium tabular-nums">{amount(statement.total_due_paise)}</dd></div>
            </dl>
            {statement.bank_txn_id != null && <p className="mt-3">Linked bank payment: #{statement.bank_txn_id}</p>}
            {(statement.stale_settlements ?? []).map((link, index) => (
              <p key={`${link.linked_id}-${index}`} className="mt-2 text-amber-800">
                Previous bank payment #{link.linked_id} · {link.origin}{link.note ? ` · ${link.note}` : ""}
              </p>
            ))}
            {(statement.stale_decisions ?? []).map((decision, index) => (
              <p key={`${decision.action}-${decision.linked_id}-${index}`} className="mt-2 text-amber-800">
                Previous {decision.action.replace(/_/g, " ")} decision{decision.note ? ` · ${decision.note}` : ""}
              </p>
            ))}
            {statement.issues.map((issue, index) => <p key={`${issue}-${index}`} className="mt-2 text-amber-800">{issue}</p>)}
            {statement.candidate_bank_payments.length > 0 && statement.bank_txn_id == null && (
              <div className="mt-3 flex flex-wrap items-end gap-2">
                <label className="text-slate-700">Bank payment
                  <select value={paymentSelections[statement.id] || ""} onChange={(event) => setPaymentSelections({ ...paymentSelections, [statement.id]: event.target.value })}
                    className="ml-2 rounded border border-slate-300 p-2">
                    <option value="">Select payment</option>
                    {statement.candidate_bank_payments.map((payment) => (
                      <option key={payment.id} value={payment.id}>{formatDisplayDate(payment.txn_date)} · {amount(payment.debit_paise)} · {payment.narration}</option>
                    ))}
                  </select>
                </label>
                <ProcessingButton pendingLabel="Linking settlement..." disabled={busy || !paymentSelections[statement.id]} className="rounded border border-slate-400 px-3 py-2 disabled:opacity-50"
                  onClick={() => decide("link_settlement", statement.id, [Number(paymentSelections[statement.id])])}>Link payment</ProcessingButton>
              </div>
            )}
            {(statement.bank_txn_id != null || statement.settlement_status === "unpaid") && (
              <ProcessingButton pendingLabel="Undoing settlement..." disabled={busy} className="mt-3 rounded border border-slate-400 px-3 py-2 disabled:opacity-50"
                onClick={() => decide("unlink_settlement", statement.id)}>Undo settlement decision</ProcessingButton>
            )}
            {statement.settlement_status === "review" && statement.bank_txn_id == null && (
              <div className="mt-3 flex flex-wrap items-end gap-2">
                <label>Non-payment as of <input aria-label="Non-payment as-of date" type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)}
                  className="ml-2 rounded border border-slate-300 p-2" /></label>
                <ProcessingButton pendingLabel="Recording unpaid settlement..." disabled={busy || !asOf || !note.trim()} className="rounded border border-slate-400 px-3 py-2 disabled:opacity-50"
                  onClick={() => decide("mark_unpaid", statement.id, [], `${asOf}: ${note}`)}>Record unpaid</ProcessingButton>
              </div>
            )}
          </div>
        ))}
      </section>
      {data.unmatched_bank_payments.length > 0 && (
        <section aria-labelledby="card-unmatched-payments" className="space-y-2">
          <h4 id="card-unmatched-payments" className="font-semibold text-slate-900">Unmatched bank payments</h4>
          <p className="text-sm text-slate-600">These payments are not linked to a statement and need review.</p>
          <ul className="space-y-2">
            {data.unmatched_bank_payments.map((payment) => (
              <li key={payment.id} className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
                <span>{formatDisplayDate(payment.txn_date)} · {amount(payment.debit_paise)}</span>
                <p className="mt-1 text-slate-700">{payment.narration}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="card-purchases-title" className="space-y-3">
        <h4 id="card-purchases-title" className="font-semibold text-slate-900">Purchases and receipts</h4>
        {data.purchases.length === 0 && <p className="text-sm text-slate-600">No card purchases or pending tracker entries were found.</p>}
        {data.purchases.map((purchase) => (
          <div key={purchase.line_id == null ? `pending-${purchase.expense_entry_id}` : `line-${purchase.line_id}`}
            className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                {purchase.line_id != null && purchase.statement_active && (
                  <input type="checkbox" aria-label={`Select charge ${purchase.merchant} ${purchase.line_id}`}
                    checked={selectedLines.includes(purchase.line_id)}
                    onChange={(event) => setSelectedLines(event.target.checked
                      ? [...selectedLines, purchase.line_id!] : selectedLines.filter((id) => id !== purchase.line_id))}
                    className="mr-2" />
                )}
                <strong>{purchase.merchant || "Unknown merchant"}</strong> · {formatDisplayDate(purchase.txn_date)}
                <p className="mt-1 text-slate-600">{purchase.purchase_status === "pending" ? "Statement pending" : `Purchase: ${purchase.purchase_status}`}</p>
              </div>
              <strong className="tabular-nums">{amount(purchase.amount_paise)}</strong>
            </div>
            {purchase.line_id != null && (
              <div className="mt-3 space-y-2">
                <p>{receiptLabels[purchase.receipt_status]}</p>
                {(purchase.stale_links ?? []).map((link, index) => (
                  <p key={`${link.link_type}-${link.linked_id}-${index}`} className="text-amber-800">
                    Previous {link.link_type === "expense" ? "tracker entry" : "receipt"} #{link.linked_id} · {link.origin}
                    {link.note ? ` · ${link.note}` : ""}
                  </p>
                ))}
                {(purchase.stale_decisions ?? []).map((decision, index) => (
                  <p key={`${decision.action}-${decision.linked_id}-${index}`} className="text-amber-800">
                    Previous {decision.action.replace(/_/g, " ")} decision{decision.note ? ` · ${decision.note}` : ""}
                  </p>
                ))}
                {purchase.expense_entry_id == null && purchase.candidate_expense_ids.map((candidate) => {
                  const expense = data.available_expenses.find((item) => item.id === candidate);
                  return <div key={`expense-${candidate}`} className="flex flex-wrap items-center gap-2 text-slate-700">
                    <span>Tracker suggestion: {expense?.vendor_name || expense?.description || `#${candidate}`}</span>
                    <ProcessingButton pendingLabel="Rejecting tracker suggestion..." disabled={busy} className="rounded border border-slate-400 px-2 py-1 disabled:opacity-50"
                      onClick={() => decide("reject_expense_suggestion", purchase.line_id!, [candidate])}>Reject tracker suggestion</ProcessingButton>
                  </div>;
                })}
                {(purchase.rejected_expense_ids ?? []).map((candidate) => <ProcessingButton pendingLabel="Restoring tracker suggestion..." key={`restore-expense-${candidate}`} disabled={busy}
                  className="mr-2 rounded border border-slate-400 px-2 py-1 disabled:opacity-50"
                  onClick={() => decide("restore_expense_suggestion", purchase.line_id!, [candidate])}>Restore tracker suggestion #{candidate}</ProcessingButton>)}
                {purchase.voucher_id == null && purchase.candidate_voucher_ids.map((candidate) => {
                  const receipt = data.available_receipts.find((item) => item.id === candidate);
                  return <div key={`receipt-${candidate}`} className="flex flex-wrap items-center gap-2 text-slate-700">
                    <span>Receipt suggestion: {receipt?.voucher_code || `#${candidate}`}</span>
                    <ProcessingButton pendingLabel="Rejecting receipt suggestion..." disabled={busy} className="rounded border border-slate-400 px-2 py-1 disabled:opacity-50"
                      aria-label={`Reject receipt suggestion ${receipt?.voucher_code || candidate}`}
                      onClick={() => decide("reject_receipt_suggestion", purchase.line_id!, [candidate])}>Reject suggestion</ProcessingButton>
                  </div>;
                })}
                {(purchase.rejected_voucher_ids ?? []).map((candidate) => <ProcessingButton pendingLabel="Restoring receipt suggestion..." key={`restore-receipt-${candidate}`} disabled={busy}
                  className="mr-2 rounded border border-slate-400 px-2 py-1 disabled:opacity-50"
                  onClick={() => decide("restore_receipt_suggestion", purchase.line_id!, [candidate])}>Restore receipt suggestion #{candidate}</ProcessingButton>)}
                {purchase.expense_entry_id != null && <ProcessingButton pendingLabel="Undoing tracker link..." disabled={busy} className="mr-2 rounded border border-slate-400 px-3 py-1.5 disabled:opacity-50"
                  onClick={() => decide("unlink_expense", purchase.line_id!)}>Undo tracker link</ProcessingButton>}
                {purchase.voucher_id != null ? (
                  <>
                    <a className="mr-2 text-blue-700 underline" href={api.voucherFileUrl(societyId, purchase.voucher_id)} target="_blank" rel="noreferrer">View receipt</a>
                    <ProcessingButton pendingLabel="Undoing receipt link..." aria-label={`Undo receipt for ${purchase.merchant}`} disabled={busy}
                      className="rounded border border-slate-400 px-3 py-1.5 disabled:opacity-50"
                      onClick={() => decide("unlink_receipt", purchase.line_id!)}>Undo receipt</ProcessingButton>
                  </>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    <label>Receipt
                      <select aria-label={`Receipt for ${purchase.merchant}`} value={receiptSelections[purchase.line_id] || ""}
                        onChange={(event) => setReceiptSelections({ ...receiptSelections, [purchase.line_id!]: event.target.value })}
                        className="ml-2 max-w-full rounded border border-slate-300 p-2">
                        <option value="">Select receipt</option>
                        {data.available_receipts.map((receipt) => (
                          <option key={receipt.id} value={receipt.id}>{receipt.voucher_code} · {receipt.file_name} · {amount(receipt.ocr_amount_paise)}</option>
                        ))}
                      </select>
                    </label>
                    <ProcessingButton pendingLabel="Verifying receipt..." disabled={busy || !purchase.statement_active || !receiptSelections[purchase.line_id]} className="rounded border border-slate-400 px-3 py-2 disabled:opacity-50"
                      onClick={() => decide("link_receipt", purchase.line_id!, [Number(receiptSelections[purchase.line_id!])])}>Verify receipt</ProcessingButton>
                    {receiptSelections[purchase.line_id] && <a className="self-center text-blue-700 underline"
                      href={api.voucherFileUrl(societyId, Number(receiptSelections[purchase.line_id]))} target="_blank" rel="noreferrer">View selected receipt</a>}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
        {data.available_expenses.length > 0 && (
          <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
            <label htmlFor="card-group-expense" className="font-medium">Link selected charges to tracker entry</label>
            <div className="mt-2 flex flex-wrap gap-2">
              <select id="card-group-expense" value={expenseId} onChange={(event) => setExpenseId(event.target.value)}
                className="max-w-full rounded border border-slate-300 p-2">
                <option value="">Select tracker entry</option>
                {data.available_expenses.map((expense) => <option key={expense.id} value={expense.id}>
                  {formatDisplayDate(expense.txn_date)} · {expense.vendor_name || expense.description} · {amount(expense.amount_paise)}
                </option>)}
              </select>
              <ProcessingButton pendingLabel="Linking selected charges..." disabled={busy || !expenseId || selectedLines.length === 0} className="rounded border border-slate-400 px-3 py-2 disabled:opacity-50"
                onClick={() => decide("link_expense", Number(expenseId), selectedLines)}>Link selected charges</ProcessingButton>
            </div>
            <p className="mt-2 text-slate-600">The selected charges must total the original tracker amount.</p>
          </div>
        )}
      </section>
      {data.allocations.length > 0 && <section aria-labelledby="card-allocations-title" className="space-y-3">
        <h4 id="card-allocations-title" className="font-semibold text-slate-900">Month allocations</h4>
        {data.allocations.map((allocation) => <div key={allocation.expense_entry_id} className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
          <p><span className="font-medium">Original tracker amount</span> · {amount(allocation.amount_paise)}</p>
          <p className="mt-2 font-medium">{allocation.review_status === "confirmed" ? "Confirmed allocation" : "Proposed allocation"}</p>
          <ul className="mt-1 text-slate-700">{Object.entries(allocation.months).map(([month, value]) =>
            <li key={month}>{formatMonthLabel(month)} · {amount(value)}</li>)}</ul>
          <ProcessingButton pendingLabel={allocation.review_status === "confirmed" ? "Reopening allocation..." : "Confirming allocation..."} disabled={busy || (allocation.review_status === "proposed" && !note.trim())}
            className="mt-3 rounded border border-slate-400 px-3 py-2 disabled:opacity-50"
            onClick={() => decide(allocation.review_status === "confirmed" ? "reopen_allocation" : "confirm_allocation", allocation.expense_entry_id)}>
            {allocation.review_status === "confirmed" ? "Reopen allocation" : "Confirm allocation"}
          </ProcessingButton>
        </div>)}
      </section>}
    </section>
  );
};
