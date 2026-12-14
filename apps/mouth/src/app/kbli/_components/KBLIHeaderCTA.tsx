"use client";

import { usePathname } from "next/navigation";
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

/**
 * Pages that carry their own filled red CTA. On these the header button
 * steps down to an outline, so the page shows exactly one red CTA:
 * /kbli/[code] (KBLIConsultationCTA), /kbli/builder, /kbli/decoder.
 */
const CODE_PAGE = /^\/kbli\/(\d{5})\/?$/;
const OWN_PRIMARY_CTA = [CODE_PAGE, /^\/kbli\/(builder|decoder)\/?$/];

export function pageHasOwnPrimaryCTA(pathname: string | null): boolean {
  return !!pathname && OWN_PRIMARY_CTA.some((re) => re.test(pathname));
}

export function KBLIHeaderCTA() {
  const pathname = usePathname();
  const secondary = pageHasOwnPrimaryCTA(pathname);
  // Only the public five-digit reference goes into the message and capture.
  const code = pathname?.match(CODE_PAGE)?.[1];

  return (
    <WhatsAppLeadButton
      source="kbli_navigator"
      resultHash={code}
      context={code ? { code } : undefined}
      whatsappContext={
        code
          ? [{ label: "KBLI", value: code }]
          : [{ label: "Source", value: "KBLI Navigator" }]
      }
      utm={{ page: code ? `/kbli/${code}` : "/kbli" }}
      fallbackHref={buildWhatsAppLink(
        "kbli",
        code
          ? `Hi Bali Zero, I have a question about KBLI ${code}.`
          : undefined,
      )}
      className="inline-flex min-h-11 items-center justify-center px-3 py-1.5 rounded-lg text-center text-[13px] font-semibold"
      style={
        secondary
          ? {
              background: "transparent",
              color: "var(--accent-funnel-text)",
              boxShadow: "inset 0 0 0 1px var(--accent-funnel)",
            }
          : {
              background: "var(--accent-funnel)",
              color: "var(--text-on-accent)",
            }
      }
    >
      {code ? `KBLI ${code} · WhatsApp` : "Ask on WhatsApp"}
    </WhatsAppLeadButton>
  );
}
