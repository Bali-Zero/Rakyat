import { describe, expect, it } from "vitest";
import {
  assertInitialSsrHtml,
  extractJsonLdBlocks,
  stripExecutableScripts,
} from "./ssr-html-contract";

const VALID_SSR_FIXTURE = [
  '<!DOCTYPE html><html lang="en"><head>',
  "<title>Bali Visa Agency 2027 | Bali Zero</title>",
  '<link rel="canonical" href="https://balizero.com/services/visa" />',
  '<meta property="og:url" content="https://balizero.com/services/visa" />',
  '<script id="faq-jsonld" type="application/ld+json">{"@context":"https://schema.org","@type":"FAQPage","mainEntity":[{"@type":"Question","name":"Q1","acceptedAnswer":{"@type":"Answer","text":"A1"}}]}</script>',
  '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Service","name":"Visa & Immigration","provider":{"@type":"ProfessionalService","name":"Bali Zero"}}</script>',
  "</head><body><main><h1>Visa &amp; Immigration</h1>",
  '<dl itemScope itemType="https://schema.org/Service">',
  '<dt>Service</dt><dd itemProp="serviceType">Immigration</dd>',
  '<dd itemProp="provider" itemScope itemType="https://schema.org/ProfessionalService"><span itemProp="name">Bali Zero</span></dd>',
  '<dd itemProp="areaServed">Bali</dd></dl>',
  "<section><h2>Pricing</h2><p>C1 Tourism Visit: IDR 2.300.000</p></section>",
  "<section><h2>Frequently Asked Questions</h2></section></main></body></html>",
].join("\n");

describe("BZ-025: assertInitialSsrHtml initial server HTML contract", () => {
  it("passes on a valid server-rendered service HTML document", () => {
    expect(() =>
      assertInitialSsrHtml(VALID_SSR_FIXTURE, "visa", {
        requireExactOgUrl: true,
      }),
    ).not.toThrow();
  });

  it("extracts JSON-LD scripts even when extra attributes like id='faq-jsonld' are present", () => {
    expect(extractJsonLdBlocks(VALID_SSR_FIXTURE)).toHaveLength(2);
  });

  it("fails when Pricing, prices, or microdata exist only inside <script> or JSON-LD tags", () => {
    const shell = [
      '<!DOCTYPE html><html><head><link rel="canonical" href="https://balizero.com/services/visa" />',
      '<script id="faq-jsonld" type="application/ld+json">{"@context":"https://schema.org","@type":"FAQPage","description":"Pricing 2.300.000 serviceType provider areaServed","mainEntity":[{"@type":"Question","name":"Q","acceptedAnswer":{"@type":"Answer","text":"A"}}]}</script>',
      '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Service","provider":{"@type":"ProfessionalService","name":"Bali Zero"}}</script></head>',
      "<body><main><h1>Visa</h1><h2>Pricing</h2><h2>Frequently Asked Questions</h2></main>",
      '<script>self.__next_f = ["2.300.000 <dl itemscope itemtype=https://schema.org/Service itemprop=serviceType>provider areaServed</dl>"];</script></body></html>',
    ].join("\n");
    expect(stripExecutableScripts(shell)).not.toContain("2.300.000");
    expect(() => assertInitialSsrHtml(shell, "visa")).toThrow(
      /Missing server-rendered IDR price values/,
    );
  });

  it("fails when og:url is generic /services instead of page-specific /services/visa", () => {
    const genericOgHtml = VALID_SSR_FIXTURE.replace(
      'content="https://balizero.com/services/visa"',
      'content="https://balizero.com/services"',
    );
    expect(() =>
      assertInitialSsrHtml(genericOgHtml, "visa", { requireExactOgUrl: true }),
    ).toThrow(/Missing or mismatched og:url/);
  });

  it("BZ-012: rejects GovernmentService microdata or JSON-LD and rejects hoursAvailable misuse", () => {
    const govMicrodata = VALID_SSR_FIXTURE.replace(
      'itemType="https://schema.org/Service"',
      'itemType="https://schema.org/GovernmentService"',
    );
    expect(() => assertInitialSsrHtml(govMicrodata, "visa")).toThrow(
      /GovernmentService/,
    );
    const govJsonLd = VALID_SSR_FIXTURE.replace(
      '"@type":"Service"',
      '"@type":"GovernmentService"',
    );
    expect(() => assertInitialSsrHtml(govJsonLd, "visa")).toThrow(
      /GovernmentService/,
    );
    const badHoursJsonLd = VALID_SSR_FIXTURE.replace(
      '"name":"Visa & Immigration"',
      '"name":"Visa & Immigration","hoursAvailable":"Ongoing"',
    );
    expect(() => assertInitialSsrHtml(badHoursJsonLd, "visa")).toThrow(
      /hoursAvailable/,
    );
  });
});
