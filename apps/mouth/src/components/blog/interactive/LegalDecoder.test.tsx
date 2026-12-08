import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { LegalDecoder } from "./LegalDecoder";

// A machine translation of an article once wrote status="aktif": the unknown
// key threw and took the whole Indonesian article body down.

const section = {
  id: "nib",
  original: "Nomor Induk Berusaha",
  explanation: "Business identification number",
};

describe("LegalDecoder with keys it does not know", () => {
  it("renders an unknown status as active instead of throwing", () => {
    const html = renderToStaticMarkup(
      <LegalDecoder
        title="Istilah"
        documentRef="Berbagai Peraturan"
        status={"aktif" as unknown as "active"}
        sections={[section]}
      />,
    );
    expect(html).toContain("Active");
  });

  it("renders an unknown section severity as low instead of throwing", () => {
    const html = renderToStaticMarkup(
      <LegalDecoder
        title="Istilah"
        documentRef="Berbagai Peraturan"
        sections={[
          { ...section, severity: "tinggi" as unknown as "high" },
        ]}
      />,
    );
    expect(html).toContain("Low Impact");
  });
});
