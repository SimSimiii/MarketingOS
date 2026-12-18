import type { Metadata } from "next";

import { HelpCenter } from "./help-center";

export const metadata: Metadata = { title: "Help & support · MarketingOS" };

export default function HelpPage() {
  return <HelpCenter />;
}
