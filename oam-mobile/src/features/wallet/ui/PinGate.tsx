import { useEffect, useRef, useState } from "react";
import { Platform } from "react-native";
import { TransactionPinModal } from "./TransactionPinModal";
import { cancelledError, registerPinGate } from "../model/pin-gate";

/** Root-level host for askPin(): shows the transaction-PIN sheet on request. */
export function PinGate() {
  const [open, setOpen] = useState(false);
  const pending = useRef<{ resolve: (pin: string) => void; reject: (e: unknown) => void } | null>(null);

  useEffect(() => registerPinGate((req) => {
    pending.current?.reject(cancelledError());
    pending.current = req;
    // iPhone: the "Confirm" sheet is usually still sliding away; opening a second
    // sheet during that animation fails silently. Give it a moment.
    setTimeout(() => setOpen(true), Platform.OS === "ios" ? 500 : 0);
  }), []);

  const finish = (pin: string | null) => {
    const req = pending.current;
    pending.current = null;
    setOpen(false);
    if (!req) return;
    if (pin) req.resolve(pin); else req.reject(cancelledError());
  };

  return (
    <TransactionPinModal visible={open} onCancel={() => finish(null)} onConfirm={(pin) => finish(pin)} />
  );
}
