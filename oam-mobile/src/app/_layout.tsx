import "@/shared/i18n";
import "../../global.css";
import { useEffect, useState } from "react";
import { Stack } from "expo-router";
import { PinGate } from "@/features/wallet/ui/PinGate";
import { View } from "react-native";
import { useFonts } from "expo-font";
import { GeistMono_400Regular } from "@expo-google-fonts/geist-mono";
import * as SplashScreen from "expo-splash-screen";
import { AppProviders } from "./providers";
import "@/shared/navigation/ios-back"; // iPhone: Back goes Home when there is no previous screen
import { useAuthStore } from "@/features/auth";
import * as Linking from "expo-linking";
import { referralStore, extractReferralToken } from "@/features/referrals";
import { syncPushToken } from "@/features/notifications";
import { useJobsPushRouting } from "@/features/jobs"; // oam-jobs
import { useDeliveriesPushRouting } from "@/features/deliveries/push-routing"; // oam-deliveries
import { AppSplash } from "@/features/splash/AppSplash";
import { markSplashDone } from "@/features/splash/splash-state";
import { LogBox } from "react-native";
LogBox.ignoreLogs(["Can't perform a React state update on a component that hasn't mounted yet"]);
// Dev-only: that warning comes from expo-router's own link handling (useLinking),
// not app code, and is harmless; keep it out of the Metro terminal too.
if (__DEV__ && !(globalThis as { __oamFilteredConsole?: boolean }).__oamFilteredConsole) {
  (globalThis as { __oamFilteredConsole?: boolean }).__oamFilteredConsole = true;
  const original = console.error;
  console.error = (...args: unknown[]) => {
    if (typeof args[0] === "string" && args[0].includes("hasn't mounted yet")) return;
    original(...args);
  };
}

SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    "Satoshi-Regular": require("../../assets/fonts/Satoshi-Regular.otf"),
    "Satoshi-Medium": require("../../assets/fonts/Satoshi-Medium.otf"),
    "Satoshi-Bold": require("../../assets/fonts/Satoshi-Bold.otf"),
    "ClashDisplay-Medium": require("../../assets/fonts/ClashDisplay-Medium.otf"),
    "ClashDisplay-Bold": require("../../assets/fonts/ClashDisplay-Bold.otf"),
    GeistMono_400Regular,
  });

  const status = useAuthStore((s) => s.status);
  const hydrate = useAuthStore((s) => s.hydrate);

  // Keep the custom splash up long enough for its wordmark animation to play.
  const [minTimePassed, setMinTimePassed] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setMinTimePassed(true), 2800);
    return () => clearTimeout(t);
  }, []);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  // Capture inbound referral links (/refer-<slug>-<code>) for the sign-up flow.
  useEffect(() => {
    Linking.getInitialURL().then((url) => {
      const tok = extractReferralToken(url);
      if (tok) referralStore.set(tok);
    });
    const sub = Linking.addEventListener("url", ({ url }) => {
      const tok = extractReferralToken(url);
      if (tok) referralStore.set(tok);
    });
    return () => sub.remove();
  }, []);

  // Register this device for push once the user is signed in.
  useEffect(() => {
    if (status === "authenticated") syncPushToken();
  }, [status]);

  // oam-jobs: tapping a jobs notification opens the matching screen.
  useJobsPushRouting(status === "authenticated");
  // oam-deliveries: delivery / rider notifications.
  useDeliveriesPushRouting(status === "authenticated");

  const dataReady = (fontsLoaded || Boolean(fontError)) && status !== "loading";
  const ready = dataReady && minTimePassed;

  useEffect(() => {
    if (ready) {
      SplashScreen.hideAsync();
      markSplashDone();   // lets entry animations start once the splash is gone
    }
  }, [ready]);

  return (
    <AppProviders>
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Screen name="index" />
        <Stack.Screen name="(auth)" />
        <Stack.Screen name="(app)" />
      </Stack>
      <PinGate />
      {!ready && (
        <View style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0 }}>
          <AppSplash onReady={() => SplashScreen.hideAsync().catch(() => {})} />
        </View>
      )}
    </AppProviders>
  );
}
