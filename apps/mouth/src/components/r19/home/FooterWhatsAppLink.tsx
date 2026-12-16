"use client";

import type { ReactNode } from "react";
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

/**
 * The home footer's WhatsApp link. A tracked lead handoff
 * (source "footer_whatsapp", DAI-270) that replaced the deprecated
 * home_whatsapp_cta bare link, so a chat started from the footer carries a
 * lead_source. If the capture fails it falls back to the same home wa.me
 * link, greeting and utm parameters included.
 */
export function FooterWhatsAppLink({ children }: { children: ReactNode }) {
  return (
    <WhatsAppLeadButton
      source="footer_whatsapp"
      context={{ trigger: "footer", page: "home" }}
      whatsappContext={[{ label: "Source", value: "Website footer" }]}
      utm={{ page: "/" }}
      fallbackHref={buildWhatsAppLink("home")}
    >
      {children}
    </WhatsAppLeadButton>
  );
}
