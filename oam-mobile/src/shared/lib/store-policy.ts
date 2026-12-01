/**
 * What the iPhone app may show (App Store review rules).
 *
 * Guideline 3.1.1: no buying or selling of digital codes, gift cards or
 * currencies for other platforms, and no digital upgrades paid outside Apple's
 * In-App Purchase. Those screens stay on Android and the website; on iPhone
 * their tiles, buttons and routes are hidden. Plans bought elsewhere still work.
 *
 * Guideline 5.1.1(v): shopping that doesn't need an account must be open to
 * signed-out visitors (GUEST_SCREENS).
 */
import { Platform } from "react-native";

export const IS_IOS = Platform.OS === "ios";

/** Screens (route names) not offered in the iPhone app. */
export const IOS_HIDDEN_SCREENS = new Set<string>([
  "giftcards",        // G2A gift cards & digital codes
  "giftcard-trade",   // buy / sell gift cards
  "rmb",              // buying a foreign currency
  "betting",          // funding a betting-platform wallet
  "epin",             // recharge-card PINs (codes)
  "upgrade",          // marketplace seller plans
  "boost",            // artisan profile boosts
  "jobs-plans",       // employer plans
]);

export function hiddenOnIos(screen: string): boolean {
  return IS_IOS && IOS_HIDDEN_SCREENS.has(screen);
}

/** Screens a signed-out visitor may open (browse-only; actions ask to sign in). */
export const GUEST_SCREENS = new Set<string>([
  "marketplace", "market-browse", "listing",
  "ecommerce", "ecommerce-company",
  "company-about", "company-contact", "company-terms", "company-privacy", "company-refund",
]);
