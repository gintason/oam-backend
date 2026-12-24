import { api } from "@/shared/api";

export type FundInit = {
  transaction: { internal_reference: string; status: string; amount: string; currency: string };
  authorization_url: string;
  reference: string;
};

export type FundVerify = {
  id: string;
  service_type: string;
  provider: string;
  status: string; // "success" | "pending" | "failed" | ...
  amount: string;
  currency: string;
  internal_reference: string;
  provider_reference: string;
  created_at: string;
  updated_at: string;
};

export type PersonalAccount = { account_number: string; bank_name: string; account_name: string };

export const paymentsApi = {
  /** The customer's permanent O.A.M account number (null until created). */
  getAccountNumber: () =>
    api.get<{ enabled: boolean; account: PersonalAccount | null }>("/payments/account-number/").then((r) => r.data),
  createAccountNumber: (bvn: string) =>
    api.post<{ enabled: boolean; account: PersonalAccount }>("/payments/account-number/", { bvn }).then((r) => r.data),

  fundInit: (input: { amount: number | string; currency?: string; callback_url?: string }) =>
    api
      .post<FundInit>("/payments/fund/", { currency: "NGN", ...input })
      .then((r) => r.data),

  verifyFunding: (reference: string) =>
    api.get<FundVerify>(`/payments/fund/verify/${reference}/`).then((r) => r.data),
};
