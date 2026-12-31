import { describe, expect, it } from "vitest";
import * as idPage from "@/app/(blog)/id/[category]/[slug]/page";
import * as itPage from "@/app/(blog)/it/[category]/[slug]/page";
import * as ruPage from "@/app/(blog)/ru/[category]/[slug]/page";
import * as frPage from "@/app/(blog)/fr/[category]/[slug]/page";

describe("Localized article routes enable on-demand ISR in Next 16", () => {
  it.each([
    ["id", idPage],
    ["it", itPage],
    ["ru", ruPage],
    ["fr", frPage],
  ] as const)(
    "/%s/[category]/[slug] exports revalidate = 3600 and generateStaticParams()",
    (_locale, mod) => {
      expect(mod.revalidate).toBe(3600);
      expect(typeof mod.generateStaticParams).toBe("function");
      expect(mod.generateStaticParams()).toEqual([]);
    },
  );
});
