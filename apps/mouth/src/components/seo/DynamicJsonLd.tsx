"use client";

import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  SSOT_ADDRESS,
  SSOT_CONTACT_POINTS,
  SSOT_DESCRIPTION,
  SSOT_FOUNDING_DATE,
  SSOT_LEGAL_NAME,
} from "./ssot-organization";

interface PageSchema {
  "@context": string;
  "@type": string | string[];
  [key: string]: unknown;
}

export function DynamicJsonLd() {
  const pathname = usePathname();
  const [pageSchemas, setPageSchemas] = useState<PageSchema[]>([]);
  const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

  useEffect(() => {
    const schemas: PageSchema[] = [];

    // Note: Article JSON-LD and Service JSON-LD (/services & /services/[slug])
    // are rendered server-side in their respective page components so crawlers
    // receive them in initial HTML without JS and without duplicate FAQPage /
    // ProfessionalService graphs.

    // CONTACT PAGE: /contact
    if (pathname === "/contact") {
      const contactPageSchema = {
        "@context": "https://schema.org",
        "@type": "ContactPage",
        name: "Contact Bali Zero",
        description:
          "Get in touch with Bali Zero for visa, immigration, and business consulting services in Bali, Indonesia",
        url: `${baseUrl}/contact`,
        mainEntity: {
          "@type": "Organization",
          "@id": `${baseUrl}/#organization`,
          name: "Bali Zero",
          url: `${baseUrl}/`,
          foundingDate: SSOT_FOUNDING_DATE,
          address: SSOT_ADDRESS,
          contactPoint: SSOT_CONTACT_POINTS,
        },
      };
      schemas.push(contactPageSchema);
    }

    // TEAM PAGE: /team
    if (pathname === "/team") {
      const aboutPageSchema = {
        "@context": "https://schema.org",
        "@type": "AboutPage",
        name: "Bali Zero Team",
        description:
          "Meet the expert team at Bali Zero - visa, immigration, and business consulting professionals in Bali, Indonesia",
        url: `${baseUrl}/team`,
        mainEntity: {
          "@type": "Organization",
          "@id": `${baseUrl}/#organization`,
          name: "Bali Zero",
          legalName: SSOT_LEGAL_NAME,
          alternateName: "Bali Zero Team",
          url: `${baseUrl}/`,
          description: SSOT_DESCRIPTION,
          foundingDate: SSOT_FOUNDING_DATE,
          numberOfEmployees: {
            "@type": "QuantitativeValue",
            value: "10-50",
          },
          address: SSOT_ADDRESS,
        },
      };
      schemas.push(aboutPageSchema);
    }

    setPageSchemas(schemas);
  }, [pathname, baseUrl]);

  if (pageSchemas.length === 0) return null;

  return (
    <>
      {pageSchemas.map((schema, index) => {
        const schemaType = schema["@type"] || "schema";
        const schemaTypeStr = Array.isArray(schemaType)
          ? schemaType[0]
          : schemaType;
        const uniqueId = `json-ld-${schemaTypeStr.toLowerCase()}-${index}`;
        return (
          <script
            key={uniqueId}
            id={uniqueId}
            type="application/ld+json"
            dangerouslySetInnerHTML={{
              __html: serializeJsonLd(schema),
            }}
          />
        );
      })}
    </>
  );
}
