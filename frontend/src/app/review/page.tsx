import type { Metadata } from "next";

import { ClientReviewView } from "./review-view";

export const metadata: Metadata = {
  title: "Email for review | MarketingOS",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function ClientReviewPage() {
  return <ClientReviewView />;
}
