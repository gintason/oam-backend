import { useEffect } from "react";
import { View, type ColorValue } from "react-native";
import { Redirect, Tabs, useRouter, useSegments } from "expo-router";
import { Home as HomeIcon, Wallet as WalletIcon, Receipt as OrdersIcon, MessageCircle as MessagesIcon, User as UserIcon, type LucideIcon } from "lucide-react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useAuthStore } from "@/features/auth";
import { colors, fonts } from "@/shared/theme";
import { sessionEvents } from "@/shared/api";
import { GUEST_SCREENS, hiddenOnIos } from "@/shared/lib/store-policy";

const BAR_BG = "#0a0a0a";
const INACTIVE = "rgba(255,255,255,0.55)";

function TabBarBackground() {
  return (
    <View style={{ flex: 1, backgroundColor: BAR_BG }}>
      <View style={{ flexDirection: "row", height: 4 }}>
        <View style={{ flex: 1, backgroundColor: colors.brand.red }} />
        <View style={{ flex: 1, backgroundColor: colors.brand.green }} />
      </View>
    </View>
  );
}

function TabIcon({ Icon, color, focused }: { Icon: LucideIcon; color: ColorValue; focused: boolean }) {
  return (
    <View
      style={{
        height: 30,
        width: 48,
        borderRadius: 15,
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: focused ? "rgba(11,115,39,0.28)" : "transparent",
      }}
    >
      <Icon color={color as string} size={20} strokeWidth={focused ? 2.1 : 1.75} />
    </View>
  );
}

export default function AppLayout() {
  const insets = useSafeAreaInsets();
  const status = useAuthStore((s) => s.status);
  const segments = useSegments();
  const router = useRouter();
  const screen = String(segments[segments.length - 1] ?? "");
  const guest = status !== "authenticated";
  const signInHref = status === "locked" ? "/welcome-back" : "/sign-in";

  // Guest tried an account-only action (like, comment, message): go sign in.
  useEffect(() => {
    if (!guest) return;
    return sessionEvents.onSignInNeeded(() => router.push(signInHref as never));
  }, [guest, signInHref, router]);

  if (status === "loading") return null;
  // Signed-out visitors may browse the marketplace and shop (App Store 5.1.1(v));
  // everything else needs an account.
  if (guest && !GUEST_SCREENS.has(screen)) return <Redirect href={signInHref as never} />;
  // Not offered in the iPhone app (App Store 3.1.1) — e.g. an old link or notification.
  if (hiddenOnIos(screen)) return <Redirect href="/home" />;

  return (
    <Tabs
      backBehavior="history"   // Back = previous screen (default was the first tab: Notifications)
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: "#FFFFFF",
        tabBarInactiveTintColor: INACTIVE,
        tabBarBackground: () => <TabBarBackground />,
        tabBarStyle: guest ? { display: "none" } : {
          backgroundColor: "transparent",
          borderTopWidth: 0,
          height: 64 + insets.bottom,
          paddingTop: 6,
          paddingBottom: 8 + insets.bottom,
          elevation: 0,
        },
        tabBarLabelStyle: { fontFamily: fonts.medium, fontSize: 11 },
      }}
    >
      <Tabs.Screen name="notifications" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="home" options={{ title: "Home", tabBarIcon: ({ color, focused }) => <TabIcon Icon={HomeIcon} color={color} focused={focused} /> }} />
      <Tabs.Screen name="wallet" options={{ title: "Wallet", tabBarIcon: ({ color, focused }) => <TabIcon Icon={WalletIcon} color={color} focused={focused} /> }} />
      <Tabs.Screen name="orders" options={{ title: "Orders", tabBarIcon: ({ color, focused }) => <TabIcon Icon={OrdersIcon} color={color} focused={focused} /> }} />
      <Tabs.Screen name="messages" options={{ title: "Messages", tabBarIcon: ({ color, focused }) => <TabIcon Icon={MessagesIcon} color={color} focused={focused} /> }} />
      <Tabs.Screen name="profile" options={{ title: "Profile", tabBarIcon: ({ color, focused }) => <TabIcon Icon={UserIcon} color={color} focused={focused} /> }} />

      {/* Service screens — navigable, hidden from the tab bar, tab bar hidden while open. */}
      <Tabs.Screen name="marketplace" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="assistant" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="delete-account" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="blocked-users" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="bus" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="boost" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="upgrade" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="betting" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="referral" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="airtime" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="data" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="electricity" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="cable" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="education" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="epin" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="giftcard-trade" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="rmb" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="fund" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="transfer" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="transfer-wallet" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="withdraw" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="transactions" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="giftcards" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="flights" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="hotels" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="carhire" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="pickup" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="market-browse" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="listing" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="post-listing" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="my-listings" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="thread" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="artisans" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="artisans-find" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="artisan" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="artisan-register" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="artisan-verify" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="artisan-videos" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="ecommerce" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="ecommerce-company" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="motors-admin" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="company-about" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="company-contact" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="company-terms" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="company-privacy" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="company-refund" options={{ href: null, tabBarStyle: { display: "none" } }} />
      {/* oam-jobs: Jobs & Recruitment screens */}
      <Tabs.Screen name="jobs" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-search" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="job" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-applications" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-saved" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-profile" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-employer" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-company" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-post" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-pipeline" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-candidates" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-candidate" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-plans" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-messages" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="jobs-chat" options={{ href: null, tabBarStyle: { display: "none" } }} />
      {/* oam-deliveries: Delivery & Dispatch screens */}
      <Tabs.Screen name="deliveries" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="delivery-new" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="delivery" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="rider" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="rider-apply" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="rider-job" options={{ href: null, tabBarStyle: { display: "none" } }} />
      <Tabs.Screen name="rider-earnings" options={{ href: null, tabBarStyle: { display: "none" } }} />
    </Tabs>
  );
}
