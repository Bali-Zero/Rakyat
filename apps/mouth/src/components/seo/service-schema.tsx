import type { ServiceData } from "@/data/services_data";
import { SERVICES_DATA } from "@/data/services_data";
import {
  getExactSnapshotPrice,
  getTierSetFloorPrice,
} from "@/lib/pricing-snapshot";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import {
  SSOT_ADDRESS,
  SSOT_CONTACT_POINTS,
  SSOT_LEGAL_NAME,
  SSOT_TELEPHONE,
} from "./ssot-organization";

const DEFAULT_BASE_URL =
  process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

interface ServiceOfferBase {
  "@type": "Offer";
  name: string;
  description: string;
  availability: string;
}

export type ServiceOffer =
  | (ServiceOfferBase & { price: string; priceCurrency: string })
  | (ServiceOfferBase & {
      priceSpecification: {
        "@type": "UnitPriceSpecification";
        minPrice: number;
        priceCurrency: string;
        unitText?: string;
      };
    });

export function buildServiceOffers(service: ServiceData): ServiceOffer[] {
  return service.packages.flatMap((pkg): ServiceOffer[] => {
    if (pkg.livePriceFloorKeys) {
      const floorPrice = pkg.livePriceCategory
        ? getTierSetFloorPrice(pkg.livePriceCategory, pkg.livePriceFloorKeys)
        : null;
      if (!floorPrice) return [];
      return [
        {
          "@type": "Offer",
          name: pkg.name,
          description: pkg.description,
          priceSpecification: {
            "@type": "UnitPriceSpecification",
            minPrice: Number(floorPrice.replace(/\D/g, "")),
            priceCurrency: "IDR",
            ...(pkg.livePriceFloorUnit
              ? { unitText: pkg.livePriceFloorUnit.toUpperCase() }
              : {}),
          },
          availability: "https://schema.org/InStock",
        },
      ];
    }

    const exactPrice =
      pkg.livePriceCategory && pkg.livePriceKey
        ? getExactSnapshotPrice(pkg.livePriceCategory, pkg.livePriceKey)
        : null;
    if (!exactPrice) return [];

    return [
      {
        "@type": "Offer",
        name: pkg.name,
        description: pkg.description,
        price: exactPrice.replace(/\D/g, ""),
        priceCurrency: "IDR",
        availability: "https://schema.org/InStock",
      },
    ];
  });
}

export function buildServiceSchema(
  service: ServiceData,
  baseUrl: string = DEFAULT_BASE_URL,
) {
  const pageUrl = `${baseUrl}/services/${service.slug}`;
  return {
    "@context": "https://schema.org",
    "@type": "ProfessionalService",
    "@id": `${pageUrl}#service`,
    url: pageUrl,
    name: service.name,
    description: service.description,
    provider: {
      "@type": "Organization",
      "@id": `${baseUrl}/#organization`,
      name: "Bali Zero",
      legalName: SSOT_LEGAL_NAME,
      url: `${baseUrl}/`,
      logo: `${baseUrl}/static/balizero-logo-clean.png`,
      telephone: SSOT_TELEPHONE,
      address: SSOT_ADDRESS,
      contactPoint: SSOT_CONTACT_POINTS,
    },
    areaServed: {
      "@type": "Country",
      name: "Indonesia",
    },
    offers: buildServiceOffers(service),
    serviceType: service.name,
    hoursAvailable: service.timeline,
  };
}

export function ServiceJsonLd({
  service,
  baseUrl = DEFAULT_BASE_URL,
}: Readonly<{ service: ServiceData; baseUrl?: string }>) {
  const schema = buildServiceSchema(service, baseUrl);
  return (
    <script
      id={`service-jsonld-${service.slug}`}
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}

export function ServicesItemListJsonLd({
  baseUrl = DEFAULT_BASE_URL,
}: Readonly<{ baseUrl?: string }>) {
  const schema = {
    "@context": "https://schema.org",
    "@type": "ItemList",
    name: "Bali Zero Services",
    description:
      "Visa, KITAS, PT PMA company setup, tax compliance, and property due diligence services in Bali, Indonesia.",
    itemListElement: Object.values(SERVICES_DATA).map((svc, index) => ({
      "@type": "ListItem",
      position: index + 1,
      item: {
        "@type": "Service",
        name: svc.name,
        description: svc.description,
        url: `${baseUrl}/services/${svc.slug}`,
      },
    })),
  };

  return (
    <script
      id="services-itemlist-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}
