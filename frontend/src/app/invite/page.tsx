import type { Metadata } from "next";
import { InvitationForm } from "./invitation-form";

export const metadata: Metadata = { title: "Private beta invitation · MarketingOS", robots: { index: false, follow: false } };

export default function InvitationPage() {
  return <InvitationForm />;
}
