import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Lock, X } from "lucide-react";
import { walletApi } from "../services/wallet";
import { apiErrorMessage } from "../lib/api";
import { cancelledError, registerPinGate } from "../lib/pinGate";
import { ForgotPinForm } from "./ForgotPin";

const input =
  "h-11 w-full rounded-[10px] border border-hairline bg-paper px-3 text-[14px] text-ink outline-none focus:border-brand-green";

/**
 * Transaction-PIN dialog for wallet payments (bills, gift cards, RMB).
 * Users without a PIN create one here, authorised with their account password.
 */
export default function PinGate() {
  const [open, setOpen] = useState(false);
  const pending = useRef<{ resolve: (pin: string) => void; reject: (e: unknown) => void } | null>(null);
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [forgot, setForgot] = useState(false);

  useEffect(() => registerPinGate((req) => {
    pending.current?.reject(cancelledError());
    pending.current = req;
    setPassword(""); setPin(""); setConfirm(""); setError(null); setForgot(false);
    setOpen(true);
  }), []);

  const status = useQuery({ queryKey: ["wallet", "pin-gate"], queryFn: walletApi.getPinStatus, enabled: open });
  const hasPin = status.data?.has_pin;

  const finish = (value: string | null) => {
    const req = pending.current;
    pending.current = null;
    setOpen(false);
    if (!req) return;
    if (value) req.resolve(value); else req.reject(cancelledError());
  };

  const create = useMutation({
    mutationFn: () => walletApi.setPin({ pin, password }),
    onSuccess: () => { status.refetch(); finish(pin); },
    onError: (err) => setError(apiErrorMessage(err, "Couldn't set your PIN. Check your password and try again.")),
  });

  const pinOk = /^\d{4,6}$/.test(pin);
  const digits = (v: string) => v.replace(/[^\d]/g, "").slice(0, 6);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (hasPin) {
      if (!pinOk) return setError("Enter your 4–6 digit PIN.");
      return finish(pin);
    }
    if (!password) return setError("Enter your account password.");
    if (!pinOk) return setError("PIN must be 4–6 digits.");
    if (pin !== confirm) return setError("PINs don't match.");
    create.mutate();
  }

  if (!open) return null;
  if (forgot) {
    return (
      <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/40 p-4 sm:items-center" role="dialog" aria-modal="true">
        <div className="w-full max-w-sm rounded-2xl bg-paper p-5 shadow-xl">
          <ForgotPinForm onCancel={() => setForgot(false)} onDone={(p) => { status.refetch(); finish(p); }} />
        </div>
      </div>
    );
  }
  return (
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/40 p-4 sm:items-center" role="dialog" aria-modal="true">
      <form onSubmit={submit} className="w-full max-w-sm rounded-2xl bg-paper p-5 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <h2 className="flex items-center gap-2 font-display text-[17px] font-semibold text-ink">
            <Lock size={16} /> {hasPin === false ? "Create your transaction PIN" : "Enter your transaction PIN"}
          </h2>
          <button type="button" onClick={() => finish(null)} aria-label="Close"
                  className="-mr-1 -mt-1 rounded-lg p-1 text-muted transition hover:bg-mist hover:text-ink">
            <X size={17} />
          </button>
        </div>

        {status.isLoading ? (
          <p className="mt-4 text-[13px] text-muted">Loading…</p>
        ) : hasPin === false ? (
          <>
            <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
              Your PIN protects payments from your wallet. Confirm it's you with your account password.
            </p>
            <label className="mb-1.5 mt-3 block text-[12.5px] font-semibold text-ink">Account password</label>
            <input type="password" autoComplete="current-password" value={password}
                   onChange={(e) => setPassword(e.target.value)} className={input} />
            <div className="mt-3 grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1.5 block text-[12.5px] font-semibold text-ink">New PIN</label>
                <input type="password" inputMode="numeric" maxLength={6} value={pin}
                       onChange={(e) => setPin(digits(e.target.value))} className={`${input} tracking-[0.3em]`} />
              </div>
              <div>
                <label className="mb-1.5 block text-[12.5px] font-semibold text-ink">Confirm PIN</label>
                <input type="password" inputMode="numeric" maxLength={6} value={confirm}
                       onChange={(e) => setConfirm(digits(e.target.value))} className={`${input} tracking-[0.3em]`} />
              </div>
            </div>
          </>
        ) : (
          <>
            <p className="mt-1 text-[12.5px] text-muted">To pay from your wallet, enter your 4–6 digit PIN.</p>
            <input autoFocus type="password" inputMode="numeric" maxLength={6} value={pin} aria-label="Transaction PIN"
                   onChange={(e) => setPin(digits(e.target.value))}
                   className={`${input} mt-3 text-center text-[18px] tracking-[0.5em]`} />
            <button type="button" onClick={() => { setError(null); setForgot(true); }}
                    className="mt-2 text-[12.5px] font-medium text-brand-green hover:underline">
              Forgot PIN?
            </button>
          </>
        )}

        {error && <p className="mt-2 text-[12.5px] text-danger">{error}</p>}

        <div className="mt-4 flex gap-2">
          <button type="button" onClick={() => finish(null)}
                  className="h-11 flex-1 rounded-[10px] border border-hairline text-[14px] font-medium text-ink transition hover:bg-mist">
            Cancel
          </button>
          <button type="submit" disabled={status.isLoading || create.isPending}
                  className="h-11 flex-1 rounded-[10px] bg-brand-green text-[14px] font-medium text-white transition hover:brightness-95 disabled:opacity-50">
            {create.isPending ? "Saving…" : "Pay"}
          </button>
        </div>
      </form>
    </div>
  );
}
