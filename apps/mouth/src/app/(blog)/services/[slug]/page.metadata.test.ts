import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/services/ServicePricing", () => ({
  default: () => null,
}));
vi.mock("@/components/seo", () => ({
  BreadcrumbJsonLd: () => null,
  FAQJsonLd: () => null,
}));

import { generateMetadata } from "./page";
import { metadata as servicesLayoutMetadata } from "../layout";

function readJpegDimensions(buf: Buffer): { width: number; height: number } {
  if (buf.length < 4 || buf[0] !== 0xff || buf[1] !== 0xd8) {
    throw new Error("Invalid JPEG SOI header");
  }
  let offset = 2;
  while (offset < buf.length) {
    if (buf[offset] !== 0xff) {
      throw new Error(`Expected JPEG marker prefix 0xFF at offset ${offset}`);
    }
    while (offset < buf.length && buf[offset] === 0xff) {
      offset += 1;
    }
    if (offset >= buf.length) {
      throw new Error("Truncated JPEG marker");
    }
    const marker = buf[offset];
    offset += 1;

    if (marker === 0x00 || marker === 0xd9 || marker === 0xda) {
      throw new Error(
        `Unexpected JPEG marker 0x${marker.toString(16)} before SOF`,
      );
    }
    // Standalone lengthless markers (TEM 0x01, RST0-RST7 0xD0-0xD7, SOI 0xD8)
    if (marker === 0x01 || (marker >= 0xd0 && marker <= 0xd8)) {
      continue;
    }
    if (offset + 2 > buf.length) {
      throw new Error("Truncated JPEG segment length");
    }
    const segLen = buf.readUInt16BE(offset);
    if (segLen < 2 || offset + segLen > buf.length) {
      throw new Error(
        `Malformed JPEG segment length ${segLen} at offset ${offset}`,
      );
    }
    if (marker === 0xc0 || marker === 0xc2) {
      if (segLen < 8) {
        throw new Error(`Malformed JPEG SOF segment length ${segLen}`);
      }
      const height = buf.readUInt16BE(offset + 3);
      const width = buf.readUInt16BE(offset + 5);
      if (width === 0 || height === 0) {
        throw new Error("Invalid zero JPEG dimensions");
      }
      return { width, height };
    }
    offset += segLen;
  }
  throw new Error("No JPEG SOF0/SOF2 frame marker found in og-image.jpg");
}

describe("BZ-010: service detail and layout Open Graph / Twitter metadata", () => {
  it("public/static/og-image.jpg is a true 1200x630 JPEG under 150 KB", () => {
    const assetPath = resolve(process.cwd(), "public/static/og-image.jpg");
    const buf = readFileSync(assetPath);
    expect(buf.length).toBeLessThan(150 * 1024);
    expect(readJpegDimensions(buf)).toEqual({ width: 1200, height: 630 });
  });

  it("readJpegDimensions handles legal 0xFF fill bytes and lengthless markers while rejecting malformed SOF, post-EOI, post-SOS, stuffed-0x00, or zero-dim frames", () => {
    const assetPath = resolve(process.cwd(), "public/static/og-image.jpg");
    const realBuf = readFileSync(assetPath);
    // Legal 0xFF fill bytes + TEM (0xFF 0x01) + RST0 (0xFF 0xD0) inserted immediately after SOI
    const padded = Buffer.concat([
      realBuf.subarray(0, 2),
      Buffer.from([0xff, 0xff, 0x01, 0xff, 0xd0, 0xff]),
      realBuf.subarray(2),
    ]);
    expect(readJpegDimensions(padded)).toEqual({ width: 1200, height: 630 });

    // Truncated/malformed SOF2 segment declaring length 2
    const malformedSof = Buffer.from([
      0xff, 0xd8, 0xff, 0xc2, 0x00, 0x02, 0x08, 0x02, 0x76, 0x04, 0xb0,
    ]);
    expect(() => readJpegDimensions(malformedSof)).toThrow(
      /Malformed JPEG SOF segment length/,
    );

    // SOF2 appearing after premature EOI (0xFF 0xD9)
    const afterEoi = Buffer.from([
      0xff, 0xd8, 0xff, 0xd9, 0xff, 0xc2, 0x00, 0x0b, 0x08, 0x02, 0x76, 0x04,
      0xb0, 0x01, 0x01, 0x11, 0x00,
    ]);
    expect(() => readJpegDimensions(afterEoi)).toThrow(
      /Unexpected JPEG marker 0xd9 before SOF/,
    );

    // Readable SOF2 appearing after Start of Scan (SOS, 0xFF 0xDA)
    const afterSos = Buffer.from([
      0xff, 0xd8, 0xff, 0xda, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3f, 0x00,
      0xff, 0xc2, 0x00, 0x0b, 0x08, 0x02, 0x76, 0x04, 0xb0, 0x01, 0x01, 0x11,
      0x00,
    ]);
    expect(() => readJpegDimensions(afterSos)).toThrow(
      /Unexpected JPEG marker 0xda before SOF/,
    );

    // Readable SOF2 preceded by byte-stuffed 0xFF 0x00 before SOF
    const afterStuffedZero = Buffer.from([
      0xff, 0xd8, 0xff, 0x00, 0xff, 0xc2, 0x00, 0x0b, 0x08, 0x02, 0x76, 0x04,
      0xb0, 0x01, 0x01, 0x11, 0x00,
    ]);
    expect(() => readJpegDimensions(afterStuffedZero)).toThrow(
      /Unexpected JPEG marker 0x0 before SOF/,
    );

    // Zero-dimension SOF0 frame
    const zeroDimSof = Buffer.from([
      0xff, 0xd8, 0xff, 0xc0, 0x00, 0x0b, 0x08, 0x00, 0x00, 0x04, 0xb0, 0x01,
      0x01, 0x11, 0x00,
    ]);
    expect(() => readJpegDimensions(zeroDimSof)).toThrow(
      /Invalid zero JPEG dimensions/,
    );
  });

  it("services layout defines og:image and twitter card alongside canonical", () => {
    expect(servicesLayoutMetadata.alternates?.canonical).toBe(
      "https://balizero.com/services",
    );
    expect(servicesLayoutMetadata.openGraph?.url).toBe(
      "https://balizero.com/services",
    );
    const images = Array.isArray(servicesLayoutMetadata.openGraph?.images)
      ? servicesLayoutMetadata.openGraph?.images
      : [servicesLayoutMetadata.openGraph?.images];
    expect(images[0]).toMatchObject({
      url: "/static/og-image.jpg",
      width: 1200,
      height: 630,
    });
  });

  it.each(["visa", "company", "tax", "property"])(
    "emits page-specific canonical, openGraph, and twitter metadata for /services/%s",
    async (slug) => {
      const meta = await generateMetadata({
        params: Promise.resolve({ slug }),
      });

      const expectedUrl = `https://balizero.com/services/${slug}`;
      const expectedTitle =
        typeof meta.title === "object" &&
        meta.title !== null &&
        "absolute" in meta.title
          ? meta.title.absolute
          : meta.title;
      if (slug === "property") {
        expect(meta.title).toEqual({
          absolute: "Bali Property Due Diligence & Leasehold | Bali Zero",
        });
      }
      if (slug === "tax") {
        expect(meta.title).toEqual({
          absolute: "Indonesia Tax Compliance | NPWP, CoreTax & SPT | Bali Zero",
        });
      }
      expect(meta.alternates?.canonical).toBe(expectedUrl);
      expect(meta.openGraph?.url).toBe(expectedUrl);
      expect(meta.openGraph?.title).toBe(expectedTitle);
      expect(meta.openGraph?.description).toBe(meta.description);
      expect(meta.openGraph?.siteName).toBe("Bali Zero");

      const ogImages = Array.isArray(meta.openGraph?.images)
        ? meta.openGraph.images
        : [meta.openGraph?.images];
      expect(ogImages[0]).toMatchObject({
        url: "/static/og-image.jpg",
        width: 1200,
        height: 630,
        alt: expectedTitle,
      });

      expect(meta.twitter).toMatchObject({
        card: "summary_large_image",
        site: "@balizero",
        creator: "@balizero",
        title: expectedTitle,
        description: meta.description,
      });
      expect(meta.twitter).not.toHaveProperty("images");
    },
  );

  it.each(["unknown-service", "constructor", "__proto__", "toString"])(
    "returns not-found title and no social preview override for invalid or prototype slug %s",
    async (slug) => {
      const meta = await generateMetadata({
        params: Promise.resolve({ slug }),
      });
      expect(meta).toEqual({
        title: "Service Not Found | Bali Zero",
      });
      expect(meta.openGraph).toBeUndefined();
      expect(meta.alternates).toBeUndefined();
    },
  );
});
