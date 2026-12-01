import { View, ScrollView, Pressable, ActivityIndicator, Alert, Dimensions } from "react-native";
import { BUS_TICKETS_LIVE } from "@/shared/config/features";
import { useRouter } from "expo-router";
import { useDrawer } from "@/features/navigation";
import { useTranslation } from "react-i18next";
import {
  Smartphone, Wifi, Zap, Tv, Plus, ArrowUpRight, Send, Gift,
  Plane, BedDouble, Car, MapPinned, Store, Wrench, ShoppingBag, Menu, Bus, History, Ticket, type LucideIcon, BriefcaseBusiness, PackageCheck, GraduationCap, CreditCard, JapaneseYen
}
from "lucide-react-native";
import { NotificationBell } from "@/features/notifications/NotificationBell";
import { useTradeAvailability } from "@/features/trade/api";
import { Screen, Text } from "@/shared/ui";
import { Reveal, SpringPressable } from "@/shared/ui/motion";
import { colors } from "@/shared/theme";
import { useAuthStore } from "@/features/auth";
import { useWallets, useTransactions, pickHeadline, BalanceCard, TransactionRow } from "@/features/wallet";
import { AssistantLauncher } from "@/features/assistant";
import { hiddenOnIos } from "@/shared/lib/store-policy";

function greetingKey(): string {
  const h = new Date().getHours();
  if (h < 12) return "home.greetMorning";
  if (h < 17) return "home.greetAfternoon";
  return "home.greetEvening";
}

type Tint = "green" | "red";
type Tile = { id: string; lkey: string; label: string; Icon: LucideIcon; tint: Tint; soon?: boolean };

const GROUPS: { title: string; gkey: string; items: Tile[] }[] = [
  {
    title: "Bills & Utilities", gkey: "bills",
    items: [
      { id: "airtime", lkey: "airtime", label: "Airtime", Icon: Smartphone, tint: "green" },
      { id: "data", lkey: "data", label: "Data", Icon: Wifi, tint: "green" },
      { id: "electricity", lkey: "electricity", label: "Electricity", Icon: Zap, tint: "green" },
      { id: "cable", lkey: "cable", label: "Cable TV", Icon: Tv, tint: "green" },
      { id: "education", lkey: "education", label: "Education", Icon: GraduationCap, tint: "green" },
      { id: "epin", lkey: "epin", label: "Recharge Cards", Icon: CreditCard, tint: "green" },
    ],
  },
  {
    title: "Money", gkey: "money",
    items: [
      { id: "fund", lkey: "fund", label: "Fund", Icon: Plus, tint: "green" },
      { id: "withdraw", lkey: "withdraw", label: "Withdraw", Icon: ArrowUpRight, tint: "green" },
      { id: "transfer", lkey: "transfer", label: "Transfer", Icon: Send, tint: "green" },
      { id: "giftcards", lkey: "giftCards", label: "Gift Cards", Icon: Gift, tint: "green" },
    ],
  },
  {
    title: "Travel & more", gkey: "travel",
    items: [
      { id: "flights", lkey: "flights", label: "Flights", Icon: Plane, tint: "green" },
      { id: "hotels", lkey: "hotels", label: "Hotels", Icon: BedDouble, tint: "green" },
      { id: "carhire", lkey: "carHire", label: "Car Hire", Icon: Car, tint: "green" },
      { id: "pickup", lkey: "pickup", label: "Pick Up", Icon: MapPinned, tint: "green" },
      { id: "bus", lkey: "bus", label: "Bus Tickets", Icon: Bus, tint: "green", soon: !BUS_TICKETS_LIVE },
    ],
  },
  {
    title: "Shop & services", gkey: "shop",
    items: [
      { id: "marketplace", lkey: "marketplace", label: "Market Place", Icon: Store, tint: "green" },
      { id: "jobs", lkey: "jobs", label: "Jobs", Icon: BriefcaseBusiness, tint: "green" },
      { id: "delivery", lkey: "delivery", label: "Send Package", Icon: PackageCheck, tint: "green" },
      { id: "artisans", lkey: "artisans", label: "Artisans", Icon: Wrench, tint: "green" },
      { id: "ecommerce", lkey: "ecommerce", label: "Shop", Icon: ShoppingBag, tint: "green" },
      { id: "betting", lkey: "betting", label: "Fund Betting", Icon: Ticket, tint: "green" },
      { id: "referral", lkey: "referral", label: "Refer & Earn", Icon: Gift, tint: "green" },
    ],
  },
];

const H_PADDING = 20;
const GAP = 10;
const COLS = 4;
const TILE_W = (Dimensions.get("window").width - H_PADDING * 2 - GAP * (COLS - 1)) / COLS;

function ServiceTile({ label, Icon, tint, soon, onPress }: Pick<Tile, "label" | "Icon" | "tint" | "soon"> & { onPress: () => void }) {
  const { t } = useTranslation();
  const accent = tint === "red" ? colors.brand.red : colors.brand.green;
  const bg = tint === "red" ? "rgba(227,16,18,0.10)" : "rgba(11,115,39,0.10)";
  return (
    <SpringPressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      scaleTo={0.93}
      pressedStyle={{ borderColor: "rgba(11,115,39,0.35)", backgroundColor: "rgba(11,115,39,0.04)" }}
      style={{
        width: TILE_W,
        alignItems: "center",
        gap: 8,
        paddingVertical: 12,
        borderRadius: 14,
        borderWidth: 1,
        borderColor: colors.hairline,
        backgroundColor: colors.paper,
      }}
    >
      <View
        style={{
          width: 44,
          height: 44,
          borderRadius: 12,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: bg,
        }}
      >
        <Icon size={20} color={accent} strokeWidth={1.75} />
      </View>
      <Text
        variant="caption"
        color="ink"
        numberOfLines={2}
        adjustsFontSizeToFit
        minimumFontScale={0.8}
        style={{ textAlign: "center", fontSize: 12.5, lineHeight: 15, minHeight: 30, paddingHorizontal: 4 }}
      >
        {label}
      </Text>
      {soon ? (
        <View pointerEvents="none" style={{ position: "absolute", top: 5, right: 5, borderRadius: 999, backgroundColor: colors.brand.red, paddingHorizontal: 6, paddingVertical: 1 }}>
          <Text variant="caption" color="paper" style={{ fontSize: 8.5, lineHeight: 12, textTransform: "uppercase", letterSpacing: 0.4 }}>
            {t("common.soon", "Soon")}
          </Text>
        </View>
      ) : null}
    </SpringPressable>
  );
}

// Dashboard entrance (plays when Home mounts, i.e. after each login): header,
// greeting, wallet card, then each section with its tiles popping in.
const SECTION_START = 300;   // ms — first service section
const SECTION_STEP = 110;    // ms between sections
const TILE_STEP = 45;        // ms between tiles in a section

/** Gift card trading / RMB tiles, only when switched on (after VTU.ng KYB). */
function withTrade(groups: typeof GROUPS, trade: { giftcards: boolean; rmb: boolean }) {
  if (!trade.giftcards && !trade.rmb) return groups;
  const extra: Tile[] = [];
  if (trade.giftcards) extra.push({ id: "giftcard-trade", lkey: "giftcardTrade", label: "Buy & Sell Gift Cards", Icon: Gift, tint: "green" });
  if (trade.rmb) extra.push({ id: "rmb", lkey: "rmb", label: "Pay in China", Icon: JapaneseYen, tint: "green" });
  return groups.map((g) => (g.gkey === "bills" ? { ...g, items: [...g.items, ...extra] } : g));
}

export default function Home() {
  const trade = useTradeAvailability();
  const router = useRouter();
  const { open } = useDrawer();
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);

  const wallets = useWallets();
  const headline = pickHeadline(wallets.data?.wallets);

  function onTile(id: string) {
    if (id === "airtime") return router.push("/airtime");
    if (id === "data") return router.push("/data");
    if (id === "electricity") return router.push("/electricity");
    if (id === "cable") return router.push("/cable");
    if (id === "education") return router.push("/education" as never);
    if (id === "epin") return router.push("/epin" as never);
    if (id === "giftcard-trade") return router.push("/giftcard-trade" as never);
    if (id === "rmb") return router.push("/rmb" as never);
    if (id === "fund") return router.push("/fund");
    if (id === "transfer") return router.push("/transfer");
    if (id === "withdraw") return router.push("/withdraw");
    if (id === "giftcards") return router.push("/giftcards");
    if (id === "betting") return router.push("/betting");
    if (id === "flights") return router.push("/flights");
    if (id === "hotels") return router.push("/hotels");
    if (id === "carhire") return router.push("/carhire");
    if (id === "pickup") return router.push("/pickup");
    if (id === "bus") return router.push("/bus");
    if (id === "jobs") return router.push("/jobs" as never);
    if (id === "delivery") return router.push("/deliveries" as never);
    if (id === "marketplace") return router.push("/marketplace");
    if (id === "artisans") return router.push("/artisans");
    if (id === "ecommerce") return router.push("/ecommerce");
    if (id === "referral") return router.push("/referral");
    Alert.alert("Coming soon", "This service arrives in an upcoming update.");
  }

  return (
    <Screen edges={["top"]}>
      <ScrollView contentContainerStyle={{ padding: H_PADDING, paddingBottom: 32 }} showsVerticalScrollIndicator={false}>
        <Reveal delay={0} distance={10}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
          <Pressable onPress={open} hitSlop={8} style={{ height: 40, width: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.brand.green }}>
            <Menu size={22} strokeWidth={2} color="#FFFFFF" />
          </Pressable>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Pressable
              onPress={() => router.push("/transactions")}
              hitSlop={8}
              accessibilityLabel="Transaction history"
              style={{
                height: 40,
                flexDirection: "row",
                alignItems: "center",
                gap: 6,
                paddingHorizontal: 14,
                borderRadius: 20,
                backgroundColor: colors.mist,
              }}
            >
              <Text variant="label" color="green">{t("dashboard.history", "History")}</Text>
              <History size={18} strokeWidth={1.9} color={colors.brand.green} />
            </Pressable>
            <NotificationBell />
          </View>
        </View>
        </Reveal>

      <Reveal delay={70} from="left" distance={18}>
        <Text variant="body" color="muted" style={{ fontSize: 16 }}>
          {t(greetingKey())}
        </Text>
        <Text variant="heading" style={{ fontSize: 20, marginBottom: 18 }}>
          {user?.first_name || t("dashboard.greeting")}
        </Text>
      </Reveal>

        <Reveal delay={150} distance={22} scale={0.95}>
          <BalanceCard balance={headline?.balance} currency={headline?.currency} loading={wallets.isLoading} />
        </Reveal>

        {withTrade(GROUPS, trade)
          .map((g) => ({ ...g, items: g.items.filter((it) => !hiddenOnIos(it.id)) }))   // App Store 3.1.1
          .filter((g) => g.items.length > 0)
          .map((group, gi) => (
          <View key={group.gkey} style={{ marginTop: 22 }}>
            <Reveal delay={SECTION_START + gi * SECTION_STEP} from="left" distance={16}>
              <Text variant="title" style={{ marginBottom: 12 }}>
                {t(`dashboard.groups.${group.gkey}`)}
              </Text>
            </Reveal>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: GAP }}>
              {group.items.map((item, i) => (
                <Reveal key={item.id} delay={SECTION_START + gi * SECTION_STEP + 60 + i * TILE_STEP} distance={14} scale={0.85}>
                  <ServiceTile
                    label={t(`dashboard.services.${item.lkey}`)}
                    Icon={item.Icon}
                    tint={item.tint}
                    soon={item.soon}
                    onPress={() => onTile(item.id)}
                  />
                </Reveal>
              ))}
            </View>
          </View>
        ))}


      </ScrollView>

      <AssistantLauncher />
    </Screen>
  );
}
