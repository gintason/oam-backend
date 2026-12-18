import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { KeyRound, X } from "lucide-react";
import { walletApi } from "../services/wallet";
import { apiErrorMessage } from "../lib/api";

const input =
  "h-11 w-full rounded-[10px] border border-hairline bg-paper px-3 text-[14px] text-ink outline-none focus:border-brand-green";

/**
 * Forgot your transaction PIN? Emails a code, then sets a new PIN.
 * `onDone` receives the new PIN so the page can carry on with it.
 */
export function ForgotPinForm({ onDone, onCancel }: { onDone: (pin: string) => void; onCancel: () => void }) {
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [pin, setPin] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const digits = (v: string, n: number) => v.replace(/[^\d]/g, "").slice(0, n);

  const send = useMutation({
    mutationFn: walletApi.pinResetRequest,
    onSuccess: (r) => { setSentTo(r.sent_to); setError(null); },
    onError: (err) => setError(apiErrorMessage(err, "Couldn't send the code. Please try again.")),
  });
  const save = useMutation({
    mutationFn: () => walletApi.pinResetConfirm({ code, pin }),
    onSuccess: () => onDone(pin),
    onError: (err) => setError(apiErrorMessage(err, "Couldn't reset your PIN. Please try again.")),
  });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!sentTo) return send.mutate();
    if (code.length < 4) return setError("Enter the code from the email.");
    if (!/^\d{4,6}$/.test(pin)) return setError("PIN must be 4–6 digits.");
    if (pin !== confirm) return setError("PINs don't match.");
    save.mutate();
  }

  return (
    <form onSubmit={submit}>
      <h2 className="flex items-center gap-2 font-display text-[17px] font-semibold text-ink">
        <KeyRound size={16} /> Reset your PIN
      </h2>
      <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
        {sentTo
          ? <>We emailed a 6-digit code to <strong>{sentTo}</strong>. Enter it below with your new PIN.</>
          : "We'll email a code to your account's email address to confirm it's you."}
      </p>
      {sentTo ? (
        <>
          <label htmlFor="reset-code" className="mb-1.5 mt-3 block text-[12.5px] font-semibold text-ink">Code from the email</label>
          <input id="reset-code" autoFocus inputMode="numeric" autoComplete="one-time-code" value={code}
                 onChange={(e) => setCode(digits(e.target.value, 8))} className={`${input} tracking-[0.3em]`} />
          <div className="mt-3 grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="reset-pin" className="mb-1.5 block text-[12.5px] font-semibold text-ink">New PIN</label>
              <input id="reset-pin" type="password" inputMode="numeric" maxLength={6} value={pin}
                     onChange={(e) => setPin(digits(e.target.value, 6))} className={`${input} tracking-[0.3em]`} />
            </div>
            <div>
              <label htmlFor="reset-pin2" className="mb-1.5 block text-[12.5px] font-semibold text-ink">Confirm PIN</label>
              <input id="reset-pin2" type="password" inputMode="numeric" maxLength={6} value={confirm}
                     onChange={(e) => setConfirm(digits(e.target.value, 6))} className={`${input} tracking-[0.3em]`} />
            </div>
          </div>
        </>
      ) : null}
      {error && <p className="mt-2 text-[12.5px] text-danger">{error}</p>}
      <div className="mt-4 flex gap-2">
        <button type="button" onClick={onCancel}
                className="h-11 flex-1 rounded-[10px] border border-hairline text-[14px] font-medium text-ink transition hover:bg-mist">
          Back
        </button>
        <button type="submit" disabled={send.isPending || save.isPending}
                className="h-11 flex-1 rounded-[10px] bg-brand-green text-[14px] font-medium text-white transition hover:brightness-95 disabled:opacity-50">
          {!sentTo ? (send.isPending ? "Sending…" : "Email me a code") : save.isPending ? "Saving…" : "Save new PIN"}
        </button>
      </div>
      {sentTo ? (
        <button type="button" onClick={() => send.mutate()} className="mt-3 block w-full text-center text-[12.5px] font-medium text-brand-green">
          Send a new code
        </button>
      ) : null}
    </form>
  );
}

/** "Forgot PIN?" link that opens the reset dialog; fills the page's PIN field when done. */
export function ForgotPinLink({ onDone }: { onDone?: (pin: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}
              className="mt-1.5 text-[12.5px] font-medium text-brand-green hover:underline">
        Forgot PIN?
      </button>
      {open && (
        <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/40 p-4 sm:items-center" role="dialog" aria-modal="true">
          <div className="relative w-full max-w-sm rounded-2xl bg-paper p-5 shadow-xl">
            <button type="button" onClick={() => setOpen(false)} aria-label="Close"
                    className="absolute right-3 top-3 rounded-lg p-1 text-muted transition hover:bg-mist hover:text-ink">
              <X size={17} />
            </button>
            <ForgotPinForm onCancel={() => setOpen(false)} onDone={(p) => { setOpen(false); onDone?.(p); }} />
          </div>
        </div>
      )}
    </>
  );
}
