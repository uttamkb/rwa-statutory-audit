import React, { useCallback, useEffect, useRef, useState } from "react";
import { AuditApiClient, IncomeRow, Statements, formatInrFromPaise } from "../api/client";
import { incomeCategoryLabel } from "../lib/statements";
import { ProcessingButton } from "./ProcessingButton";

interface Props {
  api: AuditApiClient;
  societyId: number;
  months: string[];
}

export const AuditorPackPanel: React.FC<Props> = ({ api, societyId, months }) => {
  const [licence, setLicence] = useState<{ licensed: boolean; reason: string } | null>(null);
  const [key, setKey] = useState("");
  const [licenceError, setLicenceError] = useState("");
  const [income, setIncome] = useState<{ rows: IncomeRow[]; categories: string[] } | null>(null);
  const [statements, setStatements] = useState<Statements | null>(null);
  const [error, setError] = useState("");

  const latest = useRef(0);

  useEffect(() => {
    api.getLicence(societyId).then(setLicence).catch(() => undefined);
  }, [api, societyId]);

  const load = useCallback(async () => {
    const ticket = ++latest.current;
    if (months.length === 0) {
      setIncome({ rows: [], categories: [] });
      setStatements(null);
      setError("");
      return;
    }
    try {
      const [inc, st] = await Promise.all([
        api.getIncome(societyId, months),
        api.getStatements(societyId, months),
      ]);
      if (ticket !== latest.current) return; // a newer selection superseded this response
      setIncome(inc);
      setStatements(st);
      setError("");
    } catch (err) {
      if (ticket !== latest.current) return;
      setStatements(null);
      setError(err instanceof Error ? err.message : "Could not load the statements");
    }
  }, [api, societyId, months]);

  useEffect(() => {
    void load();
    return () => {
      latest.current += 1;
    };
  }, [load]);

  async function changeCategory(txnId: number, category: string) {
    try {
      await api.setIncomeCategory(societyId, txnId, category);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the category");
    }
  }

  async function applyKey() {
    setLicenceError("");
    try {
      setLicence(await api.setLicence(societyId, key));
      setKey("");
    } catch (err) {
      setLicenceError(err instanceof Error ? err.message : "Licence key was not accepted");
    }
  }

  return (
    <section aria-label="Auditor and AGM pack" className="bg-white border border-slate-200 rounded-xl p-5 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="text-sm font-bold text-slate-900">Auditor &amp; AGM Pack</h2>
          <p className="text-xs leading-5 text-slate-600 mt-1">
            Receipts &amp; payments, income &amp; expenditure and a sign-off page for your auditor. Check the income
            categories below first; the statements update as you change them.
          </p>
        </div>
        <span
          className={`text-xs font-semibold px-2.5 py-1 rounded-full ${
            licence?.licensed ? "bg-emerald-100 text-emerald-900" : "bg-amber-100 text-amber-900"
          }`}
        >
          {licence?.licensed ? "Licensed for this year" : "DRAFT — no licence key"}
        </span>
      </div>

      {!licence?.licensed && (
        <div className="flex flex-wrap items-end gap-2 text-xs">
          <label className="flex-1 min-w-[260px]">
            <span className="block text-slate-700 font-medium mb-1">Licence key (one per society per financial year)</span>
            <input
              value={key}
              onChange={(e) => setKey(e.target.value)}
              className="w-full border border-slate-300 rounded-lg px-3 py-2 font-mono"
              placeholder="Paste the key you received"
            />
          </label>
          <ProcessingButton
            type="button"
            onClick={applyKey}
            pendingLabel="Applying licence key..."
            disabled={!key.trim()}
            className="min-h-8 px-4 py-2 rounded-lg bg-blue-700 text-white font-semibold transition-colors duration-150 hover:bg-blue-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-1"
          >
            Apply key
          </ProcessingButton>
          <span className="basis-full text-slate-600">
            Without a key the pack is still produced but every page is marked DRAFT. Need a key? Write to{" "}
            <a className="text-blue-700 underline" href="mailto:uttamkb@gmail.com">uttamkb@gmail.com</a>.
          </span>
          {licenceError && <span role="alert" className="basis-full text-rose-800 font-medium">{licenceError}</span>}
        </div>
      )}

      {error && <div role="alert" className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs">{error}</div>}

      {income && income.rows.length > 0 && (
        <details open className="text-xs">
          <summary className="cursor-pointer font-semibold text-slate-800">
            Income review ({income.rows.length} credit{income.rows.length === 1 ? "" : "s"})
          </summary>
          <div className="mt-2 max-h-64 overflow-auto border border-slate-200 rounded-lg">
            <table className="w-full">
              <thead className="bg-slate-50 text-slate-700 sticky top-0">
                <tr>
                  <th className="text-left p-2">Date</th>
                  <th className="text-left p-2">Narration</th>
                  <th className="text-right p-2">Amount</th>
                  <th className="text-left p-2">Category</th>
                </tr>
              </thead>
              <tbody>
                {income.rows.map((r) => (
                  <tr key={r.txn_id} className="border-t border-slate-100">
                    <td className="p-2 whitespace-nowrap">{r.txn_date}</td>
                    <td className="p-2 break-all">{r.narration}</td>
                    <td className="p-2 text-right tabular-nums">{formatInrFromPaise(r.amount_paise)}</td>
                    <td className="p-2">
                      <select
                        aria-label={`Category for credit on ${r.txn_date} of ${formatInrFromPaise(r.amount_paise)}`}
                        value={r.category}
                        onChange={(e) => changeCategory(r.txn_id, e.target.value)}
                        className="border border-slate-300 rounded px-1.5 py-1 bg-white"
                      >
                        {income.categories.map((c) => (
                          <option key={c} value={c}>{incomeCategoryLabel(c)}</option>
                        ))}
                      </select>
                      {r.source === "MANUAL" && <span className="ml-1 text-slate-600">(set by you)</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}

      {statements && (
        <div aria-label="Statements preview" className="grid sm:grid-cols-2 gap-4 text-xs">
          <StatementTable
            title="Receipts & Payments"
            rows={[
              ["Opening bank balance", statements.opening_total_paise, true],
              ...statements.receipts.map((r) => [`Receipt: ${incomeCategoryLabel(r.category)}`, r.amount_paise, false] as [string, number, boolean]),
              ["Total receipts", statements.total_receipts_paise, true],
              ...statements.payments.map((p) => [`Payment: ${p.category}`, p.amount_paise, false] as [string, number, boolean]),
              ["Total payments", statements.total_payments_paise, true],
              ["Reconciling difference = closing − (opening + receipts − payments)", statements.reconciling_difference_paise, false],
              ["Closing bank balance", statements.closing_total_paise, true],
            ]}
          />
          <StatementTable
            title="Income & Expenditure"
            rows={[
              ...statements.income.map((r) => [`Income: ${incomeCategoryLabel(r.category)}`, r.amount_paise, false] as [string, number, boolean]),
              ["Total income", statements.total_income_paise, true],
              ["Total expenditure", statements.total_payments_paise, true],
              ["Surplus / (deficit)", statements.surplus_paise, true],
            ]}
          />
          {statements.gap_months.length > 0 && (
            <p role="alert" className="sm:col-span-2 p-2 rounded bg-amber-50 border border-amber-300 text-amber-950 font-medium">
              Months between your selection are left out: {statements.gap_months.join(", ")}. Their cash movement shows up in the reconciling difference.
            </p>
          )}
          {statements.incomplete_accounts.length > 0 && (
            <p role="alert" className="sm:col-span-2 p-2 rounded bg-amber-50 border border-amber-300 text-amber-950 font-medium">
              No balance history for account {statements.incomplete_accounts.join(", ")}; it is counted as ₹0.
            </p>
          )}
          {statements.non_income_receipts.length > 0 && (
            <p className="sm:col-span-2 text-slate-600">
              Received but not income: {statements.non_income_receipts.map((r) => `${incomeCategoryLabel(r.category)} ${formatInrFromPaise(r.amount_paise)}`).join("; ")}.
            </p>
          )}
          <p className="sm:col-span-2 text-slate-600">
            {statements.basis}. Fingerprint <span className="font-mono break-all">{statements.fingerprint.slice(0, 16)}…</span>{" "}
            is printed on the sign-off page so your auditor can match paper to file.
          </p>
        </div>
      )}
    </section>
  );
};

const StatementTable: React.FC<{ title: string; rows: Array<[string, number, boolean]> }> = ({ title, rows }) => (
  <div className="border border-slate-200 rounded-lg overflow-hidden">
    <div className="bg-slate-50 px-3 py-2 font-semibold text-slate-800">{title}</div>
    <table className="w-full">
      <tbody>
        {rows.map(([label, paise, bold], i) => (
          <tr key={i} className="border-t border-slate-100">
            <td className={`px-3 py-1.5 ${bold ? "font-semibold" : ""}`}>{label}</td>
            <td className={`px-3 py-1.5 text-right tabular-nums ${bold ? "font-semibold" : ""}`}>{formatInrFromPaise(paise)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);
