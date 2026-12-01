import { BrowserRouter, Routes, Route } from "react-router-dom";
import PinGate from "./components/PinGate";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "./lib/queryClient";
import { CurrencyProvider } from "./currency/CurrencyContext";
import { AuthProvider } from "./auth/AuthContext";
import { RequireAuth, RedirectIfAuthed } from "./routes/guards";
import AppDownloadPrompt from "./components/AppDownloadPrompt";

import LandingPage from "./LandingPage";
import SignIn from "./pages/auth/SignIn";
import PublicReceipt from "./pages/PublicReceipt";
import SignUp from "./pages/auth/SignUp";
import Referral from "./pages/Referral";
import { ReferralCapture } from "./routes/ReferralCapture";
import VerifyOtp from "./pages/auth/VerifyOtp";
import ForgotPassword from "./pages/auth/ForgotPassword";
import ResetPassword from "./pages/auth/ResetPassword";
import Dashboard from "./pages/Dashboard";
import Wallet from "./pages/Wallet";
import Earnings from "./pages/Earnings";
import Orders from "./pages/Orders";
import Inbox from "./pages/messages/Inbox";
import Chat from "./pages/messages/Chat";
import ArtisansHub from "./pages/artisans/ArtisansHub";
import FindArtisans from "./pages/artisans/FindArtisans";
import ArtisanProfile from "./pages/artisans/ArtisanProfile";
import ArtisanDashboard from "./pages/artisans/ArtisanDashboard";
import ArtisanVerify from "./pages/artisans/ArtisanVerify";
import MarketplaceHub from "./pages/marketplace/MarketplaceHub";
import BrowseListings from "./pages/marketplace/BrowseListings";
import ListingDetail from "./pages/marketplace/ListingDetail";
import SellDashboard from "./pages/marketplace/SellDashboard";
import PostListing from "./pages/marketplace/PostListing";
import MotorsAdmin from "./pages/admin/MotorsAdmin";
import About from "./pages/company/About";
import Contact from "./pages/company/Contact";
import Help from "./pages/company/Help";
import Terms from "./pages/company/Terms";
import RefundPolicy from "./pages/company/RefundPolicy";
import DeleteAccountInfo from "./pages/company/DeleteAccount";
import Privacy from "./pages/company/Privacy";
import Travel from "./pages/travel/Travel";
import Flights from "./pages/travel/Flights";
import CarHire from "./pages/travel/CarHire";
import Pickup from "./pages/travel/Pickup";
import Hotels from "./pages/travel/Hotels";
import GiftCards from "./pages/services/GiftCards";
import Ecommerce from "./pages/services/Ecommerce";
import EcommerceCompany from "./pages/services/EcommerceCompany";
import BuyAirtime from "./pages/services/BuyAirtime";
import BuyElectricity from "./pages/services/BuyElectricity";
import BuyBetting from "./pages/services/BuyBetting";
import BuyData from "./pages/services/BuyData";
import BuyCable from "./pages/services/BuyCable"
import BuyEducation from "./pages/services/BuyEducation";
import BuyEpin from "./pages/services/BuyEpin";
import GiftCardTrade from "./pages/services/GiftCardTrade";
import BuyRmb from "./pages/services/BuyRmb";
import FundWallet from "./pages/services/FundWallet";
import Withdraw from "./pages/services/Withdraw";
import Transfer from "./pages/services/Transfer";
import BusTickets from "./pages/services/BusTickets";
import BusComingSoon from "./pages/services/BusComingSoon";
import { BUS_TICKETS_LIVE } from "./config/features";
import FundCallback from "./pages/services/FundCallback";
import ServiceCallback from "./pages/services/ServiceCallback";
import PaymentCallback from "./pages/services/PaymentCallback";
import FlutterwaveCallback from "./pages/services/FlutterwaveCallback";
import Profile from "./pages/Profile";
// oam-seo: public pages for signed-out visitors and search engines
import { Navigate } from "react-router-dom";
import { RouteMeta } from "./seo/RouteMeta";
import { PublicOrApp } from "./seo/PublicOrApp";
import PublicMarketplace from "./pages/public/PublicMarketplace";
import PublicListing from "./pages/public/PublicListing";
import PublicArtisans from "./pages/public/PublicArtisans";
import PublicArtisan from "./pages/public/PublicArtisan";
import ServiceLanding from "./pages/public/ServiceLanding";
import NotFound from "./pages/public/NotFound";

// oam-jobs: Jobs & Recruitment
import { jobsRoutes } from "./routes/jobsRoutes";
// oam-deliveries: Delivery & Dispatch
import { deliveriesRoutes } from "./routes/deliveriesRoutes";
import { JobsPaymentGate } from "./pages/jobs/JobsPaymentReturn";

/**
 * App root: global providers + routes.
 *  Public:    /              (landing)
 *  Auth-only: /sign-in /sign-up  (redirect to /dashboard if already authed)
 *  /verify:   OTP screen (reached from sign-up / unverified sign-in)
 *  Protected: /dashboard     (requires a logged-in user)
 */
export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <CurrencyProvider>
        <AuthProvider>
          <BrowserRouter>
            <RouteMeta />
            <AppDownloadPrompt />
            <PinGate />
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/receipt/:reference" element={<PublicReceipt />} />
              <Route path="/:refToken" element={<ReferralCapture />} />

              <Route
                path="/sign-in"
                element={
                  <RedirectIfAuthed>
                    <SignIn />
                  </RedirectIfAuthed>
                }
              />
              <Route
                path="/sign-up"
                element={
                  <RedirectIfAuthed>
                    <SignUp />
                  </RedirectIfAuthed>
                }
              />
              <Route path="/verify" element={<VerifyOtp />} />
              <Route path="/forgot-password" element={<ForgotPassword />} />
              <Route path="/reset-password" element={<ResetPassword />} />

              <Route
                path="/dashboard"
                element={
                  <RequireAuth>
                    <Dashboard />
                  </RequireAuth>
                }
              />

              {/* Public company pages — deliberately outside RequireAuth */}

              <Route path="/about" element={<About />} />

              <Route path="/contact" element={<Contact />} />

              <Route path="/help" element={<Help />} />

              <Route path="/terms" element={<Terms />} />

              <Route path="/privacy" element={<Privacy />} />
            <Route path="/refund-policy" element={<RefundPolicy />} />
            <Route path="/delete-account" element={<DeleteAccountInfo />} />
              <Route path="/profile" element={<RequireAuth><Profile /></RequireAuth>} />

              <Route path="/marketplace" element={<PublicOrApp app={<MarketplaceHub />} pub={<PublicMarketplace />} />} />
              <Route path="/marketplace/browse" element={<PublicOrApp app={<BrowseListings />} pub={<PublicMarketplace />} />} />
              <Route path="/marketplace/sell" element={<RequireAuth><SellDashboard /></RequireAuth>} />
              <Route path="/marketplace/post" element={<RequireAuth><PostListing /></RequireAuth>} />
              <Route path="/marketplace/:id/edit" element={<RequireAuth><PostListing /></RequireAuth>} />
              <Route path="/admin/motors" element={<RequireAuth><MotorsAdmin /></RequireAuth>} />
              <Route path="/marketplace/:id" element={<PublicOrApp app={<ListingDetail />} pub={<PublicListing />} />} />
              {/* Services — airtime is live; the rest are placeholders for now */}
              <Route path="/services/airtime" element={<PublicOrApp app={<BuyAirtime />} pub={<ServiceLanding />} />} />
              <Route path="/payment/callback" element={<RequireAuth><JobsPaymentGate fallback={<PaymentCallback />} /></RequireAuth>} />
              <Route path="/payment/flutterwave-callback" element={<RequireAuth><JobsPaymentGate fallback={<FlutterwaveCallback />} /></RequireAuth>} />
              <Route path="/services/callback" element={<RequireAuth><ServiceCallback /></RequireAuth>} />
              <Route path="/services/data" element={<PublicOrApp app={<BuyData />} pub={<ServiceLanding />} />} />
              <Route path="/services/electricity" element={<PublicOrApp app={<BuyElectricity />} pub={<ServiceLanding />} />} />
              <Route path="/services/betting" element={<PublicOrApp app={<BuyBetting />} pub={<ServiceLanding />} />} />
              <Route path="/referral" element={<RequireAuth><Referral /></RequireAuth>} />
              <Route path="/services/cable" element={<PublicOrApp app={<BuyCable />} pub={<ServiceLanding />} />} />
              <Route path="/services/education" element={<PublicOrApp app={<BuyEducation />} pub={<ServiceLanding />} />} />
              <Route path="/services/epin" element={<PublicOrApp app={<BuyEpin />} pub={<ServiceLanding />} />} />
              <Route path="/services/giftcard-trade" element={<PublicOrApp app={<GiftCardTrade />} pub={<ServiceLanding />} />} />
              <Route path="/services/rmb" element={<PublicOrApp app={<BuyRmb />} pub={<ServiceLanding />} />} />
              <Route path="/services/giftcards" element={<PublicOrApp app={<GiftCards />} pub={<ServiceLanding />} />} />
              <Route path="/ecommerce" element={<RequireAuth><Ecommerce /></RequireAuth>} />
              <Route path="/ecommerce/:slug" element={<RequireAuth><EcommerceCompany /></RequireAuth>} />

              {/* Money */}
              <Route path="/wallet/fund" element={<RequireAuth><FundWallet /></RequireAuth>} />
              <Route path="/wallet/fund/callback" element={<RequireAuth><FundCallback /></RequireAuth>} />
              <Route path="/wallet/withdraw" element={<RequireAuth><Withdraw /></RequireAuth>} />
              <Route path="/wallet/send" element={<RequireAuth><Transfer /></RequireAuth>} />
              <Route path="/travel/bus" element={BUS_TICKETS_LIVE ? <PublicOrApp app={<BusTickets />} pub={<ServiceLanding />} /> : <BusComingSoon />} />
              <Route path="/wallet" element={<RequireAuth><Wallet /></RequireAuth>} />
              <Route path="/earnings" element={<RequireAuth><Earnings /></RequireAuth>} />
              <Route path="/orders" element={<RequireAuth><Orders /></RequireAuth>} />
              <Route path="/messages" element={<RequireAuth><Inbox /></RequireAuth>} />
              <Route path="/messages/:id" element={<RequireAuth><Chat /></RequireAuth>} />
              <Route path="/wallet/transactions" element={<RequireAuth><Wallet /></RequireAuth>} />

              {/* Travel & more */}
              <Route path="/travel" element={<PublicOrApp app={<Travel />} pub={<ServiceLanding />} />} />
              <Route path="/travel/flights" element={<PublicOrApp app={<Flights />} pub={<ServiceLanding />} />} />
              <Route path="/travel/hotels" element={<PublicOrApp app={<Hotels />} pub={<ServiceLanding />} />} />
              <Route path="/travel/carhire" element={<PublicOrApp app={<CarHire />} pub={<ServiceLanding />} />} />
              <Route path="/travel/pickup" element={<RequireAuth><Pickup /></RequireAuth>} />

              {/* Artisans */}
              <Route path="/artisans" element={<PublicOrApp app={<ArtisansHub />} pub={<PublicArtisans />} />} />
              <Route path="/artisans/find" element={<PublicOrApp app={<FindArtisans />} pub={<PublicArtisans />} />} />
              <Route path="/artisans/me" element={<RequireAuth><ArtisanDashboard /></RequireAuth>} />
              <Route path="/artisans/verify" element={<RequireAuth><ArtisanVerify /></RequireAuth>} />
              <Route path="/artisans/:id" element={<PublicOrApp app={<ArtisanProfile />} pub={<PublicArtisan />} />} />

              {/* oam-jobs */}
              {jobsRoutes}

              {/* oam-deliveries */}
              {deliveriesRoutes}

              {/* oam-seo: public hubs (signed-in users go straight to the app) */}
              <Route path="/bills" element={<PublicOrApp app={<Navigate to="/dashboard" replace />} pub={<ServiceLanding />} />} />
              <Route path="/send-package" element={<PublicOrApp app={<Navigate to="/deliveries/new" replace />} pub={<ServiceLanding />} />} />

              {/* Fallback: a real "not found" page (noindex) — serving the home page for
                  every unknown URL creates duplicate "soft 404" pages in search results */}
              <Route path="*" element={<NotFound />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </CurrencyProvider>
    </QueryClientProvider>
  );
}
