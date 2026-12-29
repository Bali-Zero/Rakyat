import type { Metadata } from "next";
import { GUIDE } from "./_lib/guide";
import { cookies } from "next/headers";
import { OracleShell } from "./_components/OracleShell";
import {
  INTERNAL_ACCESS_COOKIE,
  verifyInternalAccessToken,
} from "./_lib/internal-access";
import { parseOracleLocale } from "./_lib/oracle-locale";

/**
 * Reading the internal-access cookie opts this route into per-request
 * rendering. That is deliberate: deciding on the SERVER is what makes the
 * gate unforgeable (a client-side probe would either race the interview or
 * be patchable in the browser), and the page's work is client-side anyway,
 * so the server render stays cheap.
 */
export const dynamic = "force-dynamic";

type Props = { searchParams: Promise<{ lang?: string | string[] }> };

function visitLanguage(lang?: string | string[]) {
  // Match URLSearchParams.get on repeated query parameters.
  return parseOracleLocale(Array.isArray(lang) ? lang[0] : lang);
}

export async function generateMetadata({
  searchParams,
}: Props): Promise<Metadata> {
  const { title, description, locale } =
    GUIDE[visitLanguage((await searchParams).lang)];
  return {
    title: { absolute: title },
    description,
    keywords: null,
    openGraph: {
      title,
      description,
      locale,
      alternateLocale: [locale === "id_ID" ? "en_US" : "id_ID"],
      url: "https://balizero.com/visa-oracle",
      siteName: "Bali Zero",
      type: "website",
      images: [
        {
          url: "/static/og-image.jpg",
          width: 1024,
          height: 1024,
          alt: "Bali Zero",
        },
      ],
    },
    twitter: {
      creator: "@balizero",
      site: "@balizero",
      card: "summary_large_image",
      title,
      description,
      images: ["/static/og-image.jpg"],
    },
  };
}

export default async function VisaOraclePage({ searchParams }: Props) {
  const cookieStore = await cookies();
  const internalMode = verifyInternalAccessToken(
    cookieStore.get(INTERNAL_ACCESS_COOKIE)?.value,
  );
  const { lang } = await searchParams;
  const initialLanguage = visitLanguage(lang);

  return (
    <OracleShell
      internalMode={internalMode}
      initialLanguage={initialLanguage}
    />
  );
}
