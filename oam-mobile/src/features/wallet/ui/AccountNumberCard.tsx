import { useState } from "react";
import { View, Pressable } from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as Clipboard from "expo-clipboard";
import { Building2, Copy, Check, Lock } from "lucide-react-native";
import { useTranslation } from "react-i18next";
import { Text, Input, Button } from "@/shared/ui";
import { colors } from "@/shared/theme";
import { apiErrorMessage } from "@/shared/api";
import { paymentsApi } from "@/features/wallet/api/payments-api";

/**
 * "Your O.A.M account number": a permanent bank account in the customer's name.
 * Transfers into it fund the wallet automatically. Hidden while the feature is off.
 */
export function AccountNumberCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["account-number"], queryFn: paymentsApi.getAccountNumber, retry: false });
  const [open, setOpen] = useState(false);
  const [bvn, setBvn] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: () => paymentsApi.createAccountNumber(bvn),
    onSuccess: (d) => { qc.setQueryData(["account-number"], d); setBvn(""); setError(null); },
    onError: (err) => setError(apiErrorMessage(err, t("accountNumber.errCreate", "We couldn't create your account number. Please try again."))),
  });

  if (!q.data?.enabled && !q.data?.account) return null;
  const acct = q.data?.account;

  const copy = async (text: string) => {
    await Clipboard.setStringAsync(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const row = (label: string, value: string, bold?: boolean) => (
    <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
      <Text variant="caption" color="muted">{label}</Text>
      <Text variant={bold ? "title" : "label"} color="ink" style={{ flexShrink: 1, textAlign: "right" }}>{value}</Text>
    </View>
  );

  return (
    <View style={{ borderRadius: 20, borderWidth: 1, borderColor: colors.hairline, backgroundColor: colors.paper, padding: 16, marginBottom: 14 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <Building2 size={18} color={colors.brand.green} />
        <Text variant="title">{t("accountNumber.title", "Your O.A.M account number")}</Text>
      </View>

      {acct ? (
        <>
          <Text variant="caption" color="muted" style={{ marginTop: 4 }}>
            {t("accountNumber.howTo", "Transfer any amount from any bank app. Your wallet is credited automatically.")}
          </Text>
          <View style={{ marginTop: 12, borderRadius: 14, backgroundColor: colors.mist, padding: 14, gap: 10 }}>
            {row(t("accountNumber.bank", "Bank"), acct.bank_name)}
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
              <Text variant="caption" color="muted">{t("accountNumber.number", "Account number")}</Text>
              <Pressable onPress={() => copy(acct.account_number)} hitSlop={8} accessibilityLabel={t("accountNumber.copy", "Copy account number")}
                         style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                <Text variant="title" color="ink" style={{ letterSpacing: 1 }}>{acct.account_number}</Text>
                {copied ? <Check size={16} color={colors.brand.green} /> : <Copy size={16} color={colors.brand.green} />}
              </Pressable>
            </View>
            {row(t("accountNumber.name", "Name"), acct.account_name)}
          </View>
        </>
      ) : !open ? (
        <>
          <Text variant="caption" color="muted" style={{ marginTop: 4 }}>
            {t("accountNumber.pitch", "Get a personal account number in your name, then fund your wallet by bank transfer from any bank, any time.")}
          </Text>
          <Button title={t("accountNumber.get", "Get my account number")} variant="secondary" onPress={() => setOpen(true)} style={{ marginTop: 12 }} />
        </>
      ) : (
        <>
          <Text variant="caption" color="muted" style={{ marginTop: 4, marginBottom: 10 }}>
            {t("accountNumber.bvnWhy", "Banks require your BVN to open an account in your name. Your first and last name on O.A.M must match your BVN.")}
          </Text>
          {error ? <Text variant="caption" color="danger" style={{ marginBottom: 8 }}>{error}</Text> : null}
          <Input label="BVN" value={bvn} onChangeText={(v) => setBvn(v.replace(/[^\d]/g, "").slice(0, 11))} keyboardType="number-pad" placeholder="22212345678" />
          <Button
            title={t("accountNumber.create", "Create my account number")}
            loading={create.isPending}
            onPress={() => { setError(null); if (bvn.length !== 11) return setError(t("accountNumber.errBvn", "Enter your 11-digit BVN.")); create.mutate(); }}
          />
          <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginTop: 10 }}>
            <Lock size={12} color={colors.muted} />
            <Text variant="caption" color="muted" style={{ flex: 1 }}>
              {t("accountNumber.privacy", "Your BVN is sent securely to our licensed payment partner and isn't stored by O.A.M.")}
            </Text>
          </View>
        </>
      )}
    </View>
  );
}
