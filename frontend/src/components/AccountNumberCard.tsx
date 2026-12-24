import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Check, Copy, Lock } from "lucide-react";
import { paymentsApi } from "../services/payments";
import { apiErrorMessage } from "../lib/api";

/**
 * "Your O.A.M account number": a permanent bank account in the customer's name.
 * Transfers into it fund the wallet automatically. Hidden while the feature is off.
 */
export default function AccountNumberCard() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["account-number"], queryFn: paymentsApi.getAccountNumber, retry: false });
  const [bvn, setBvn] = useState("");
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: () => paymentsApi.createAccountNumber(bvn),
    onSuccess: (d) => { qc.setQueryData(["account-number"], d); setBvn(""); setError(null); },
    onError: (err) => setError(apiErrorMessage(err, "We couldn't create your account number. Please try again.")),
  });

  if (!q.data?.enabled && !q.data?.account) return null;
  const acct = q.data?.account;

  async function copy(text: string) {
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* ignore */ }
  }

  return (
    <section className="mb-5 rounded-2xl border border-hairline bg-paper p-5">
      <div className="flex items-center gap-2">
        <Building2 size={18} className="text-brand-green" />
        <h2 className="font-display text-[15px] font-semibold text-ink">Your O.A.M account number</h2>
      </div>
      {acct ? (
        <>
          <p className="mt-1 text-[12.5px] text-muted">Transfer any amount from any bank app. Your wallet is credited automatically.</p>
          <dl className="mt-3 space-y-2 rounded-xl bg-mist p-3.5 text-[13.5px]">
            <div className="flex justify-between gap-3"><dt className="text-muted">Bank</dt><dd className="font-medium text-ink">{acct.bank_name}</dd></div>
            <div className="flex items-center justify-between gap-3">
              <dt className="text-muted">Account number</dt>
              <dd className="flex items-center gap-2 font-semibold tracking-wider text-ink">
                {acct.account_number}
                <button type="button" onClick={() => copy(acct.account_number)} aria-label="Copy account number"
                        className="rounded-md p-1 text-brand-green transition hover:bg-paper">
                  {copied ? <Check size={15} /> : <Copy size={15} />}
                </button>
              </dd>
            </div>
            <div className="flex justify-between gap-3"><dt className="text-muted">Name</dt><dd className="text-right font-medium text-ink">{acct.account_name}</dd></div>
          </dl>
        </>
      ) : !open ? (
        <>
          <p className="mt-1 text-[12.5px] text-muted">Get a personal account number in your name, then fund your wallet by bank transfer from any bank, any time.</p>
          <button type="button" onClick={() => setOpen(true)}
                  className="mt-3 h-11 w-full rounded-[11px] border border-brand-green text-[14px] font-semibold text-brand-green transition hover:bg-brand-green/5">
            Get my account number
          </button>
        </>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); setError(null); if (bvn.length !== 11) return setError("Enter your 11-digit BVN."); create.mutate(); }}>
          <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
            Banks require your BVN to open an account in your name. Your first and last name on O.A.M must match your BVN.
          </p>
          <label htmlFor="bvn" className="mb-1.5 mt-3 block text-[12.5px] font-semibold text-ink">BVN</label>
          <input id="bvn" inputMode="numeric" autoComplete="off" maxLength={11} value={bvn}
                 onChange={(e) => setBvn(e.target.value.replace(/[^\d]/g, "").slice(0, 11))}
                 className="h-11 w-full rounded-[10px] border border-hairline bg-paper px-3 text-[15px] tracking-[0.2em] text-ink outline-none focus:border-brand-green" />
          {error && <p className="mt-2 text-[12.5px] text-danger">{error}</p>}
          <button type="submit" disabled={create.isPending}
                  className="mt-3 h-11 w-full rounded-[11px] bg-brand-green text-[14px] font-semibold text-white transition hover:brightness-95 disabled:opacity-60">
            {create.isPending ? "Creating…" : "Create my account number"}
          </button>
          <p className="mt-2 flex items-center gap-1.5 text-[11.5px] text-muted">
            <Lock size={12} /> Your BVN is sent securely to our licensed payment partner and isn't stored by O.A.M.
          </p>
        </form>
      )}
    </section>
  );
}
