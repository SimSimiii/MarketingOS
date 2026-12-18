import type { Metadata } from "next";

import { FirstCampaignStart } from "./first-campaign-start";

export const metadata: Metadata = { title: "Your first campaign · MarketingOS" };

export default function OnboardingPage() {
  return <FirstCampaignStart />;
}
