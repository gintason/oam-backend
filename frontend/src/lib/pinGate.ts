/**
 * Ask for the transaction PIN from anywhere (e.g. inside an API call):
 *
 *   const pin = await askPin();
 *
 * <PinGate /> (mounted once in App) shows the PIN dialog and settles the promise.
 * Cancelling rejects with an error whose message is shown as-is.
 */
type Request = { resolve: (pin: string) => void; reject: (err: unknown) => void };

let show: ((req: Request) => void) | null = null;

export function cancelledError() {
  return { response: { status: 499, data: { detail: "Payment cancelled." } }, message: "Payment cancelled." };
}

export function askPin(): Promise<string> {
  return new Promise((resolve, reject) => {
    if (!show) return reject({ message: "Couldn't open the PIN box. Please refresh and try again." });
    show({ resolve, reject });
  });
}

/** Used by <PinGate /> only. */
export function registerPinGate(fn: (req: Request) => void) {
  show = fn;
  return () => { if (show === fn) show = null; };
}
