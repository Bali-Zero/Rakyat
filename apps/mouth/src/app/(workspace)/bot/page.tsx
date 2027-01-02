import type { Metadata } from "next";
import FollowupDesk from "./FollowupDesk";

export const metadata: Metadata = {
  title: "WhatsApp assistant",
  robots: { index: false, follow: false },
};

export default function BotPage() {
  return <FollowupDesk />;
}
