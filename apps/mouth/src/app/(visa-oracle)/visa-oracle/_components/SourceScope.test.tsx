import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, within } from "@testing-library/react";
import { sourceList } from "../_lib/source-scope";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import type { OracleFacts } from "../_lib/tree";
import type { OutcomeSource } from "../_lib/outcome-view-model";
import { OutcomeSheet } from "./OutcomeSheet";

afterEach(cleanup);
const national = "https://www.imigrasi.go.id";
function page(code: string): OutcomeSource {
  return {
    id: "page-" + code,
    authority: "OFFICIAL_PORTAL",
    primary: true,
    title: "Visa pendidikan (" + code + ")",
    url:
      national + "/id/detail-visa/" + code.toLowerCase() + "-visa-pendidikan",
    publisher: "Immigration",
    freshness: "CURRENT",
    effectiveAtIso: "2025-06-01T00:00:00Z",
    observedAtIso: "2026-12-15T17:19:57Z",
  };
}

const registerId = "6f5135f2-1f77-571f-88ed-26d1d2b9efba";
const catalogue = national + "/wna/daftar-visa-indonesia";
function catalogueResponse(code: string, suffix = "") {
  const r = makeVisaOracleResponse();
  r.sources[0].source_record_id = registerId;
  r.sources[0].canonical_url = catalogue + suffix;
  r.sources[0].locators = [
    { kind: "PAGE", value: "/wna/daftar-visa-indonesia/" + code },
  ];
  r.display.candidates[0].product_code = code;
  r.decision.candidates[0].product_code = code;
  r.decision.candidates[0].source_refs = [registerId];
  return r;
}
describe.each(["en", "id"] as const)("catalogue evidence in %s", (lang) => {
  it.each(["B1", "C1", "C2", "C6"])(
    "labels %s only after verifying the locator",
    (code) => {
      const resolved = buildEngineOutcome(catalogueResponse(code));
      const { items } = show(lang, code, [...resolved.sources]);
      expect(items[0]).toHaveTextContent(
        lang === "en" ? "Visa catalogue entry" : "Entri katalog visa",
      );
      expect(items[0]).toHaveAttribute("data-visa-reference", code);
      expect(items[0].querySelector("a")).toHaveAttribute(
        "href",
        catalogue + "/" + code,
      );
    },
  );
  it.each([false, true])(
    "does not promote a pre-suffixed URL with missing or wrong locator (%s)",
    (wrong) => {
      const r = catalogueResponse("C1", "/C1");
      r.sources[0].locators = wrong
        ? [{ kind: "PAGE", value: "/wna/daftar-visa-indonesia/B1" }]
        : [];
      const { items } = show(lang, "C1", [...buildEngineOutcome(r).sources]);
      expect(items[0].querySelector("a")).toHaveAttribute(
        "href",
        catalogue + "/C1",
      );
      expect(items[0]).not.toHaveAttribute("data-visa-reference");
    },
  );
});
it("does not promote a shared record to one of the visible citations", () => {
  const resolved = buildEngineOutcome(catalogueResponse("C1"));
  if (resolved.state !== "SUPPORTED_CANDIDATES") throw Error("fixture");
  const c = resolved.candidates[0];
  const other = { ...c, code: "C2", id: "second" };
  expect(sourceList(resolved.sources, [c])[0].code).toBe("C1");
  expect(sourceList(resolved.sources, [c, other])[0].code).toBeUndefined();
  expect(sourceList(resolved.sources, [other, c])[0].code).toBeUndefined();
});

function show(
  language: "en" | "id",
  code = "E30B",
  sources = [page("E30A"), page("E30B")],
  references = sources.map((s) => s.id),
  specialised = false,
) {
  const base = buildEngineOutcome(makeVisaOracleResponse());
  if (base.state !== "SUPPORTED_CANDIDATES")
    throw Error("expected supported fixture");
  const candidate = base.candidates[0];
  const outcome: typeof base = {
    ...base,
    sources,
    candidates: [
      {
        ...candidate,
        code,
        name: { en: code, id: code },
        decisionReasons: candidate.decisionReasons.map((r) => ({
          ...r,
          sourceIds: references,
        })),
      },
    ],
  };
  const facts: OracleFacts = specialised
    ? { category: "study", study_formal_exchange: "yes" }
    : { category: "study" };
  const { container } = render(
    <OutcomeSheet language={language} outcome={outcome} facts={facts} />,
  );
  const panel = container.querySelector<HTMLDetailsElement>(
    ".oracle-outcome__legal",
  )!;
  return { panel, items: [...panel.querySelectorAll("li")] };
}
describe.each(["en", "id"] as const)("source scope in %s", (lang) => {
  it.each(["E30A", "E30B"])(
    "puts the page of %s before the related reference",
    (code) => {
      const other = code === "E30B" ? "E30A" : "E30B";
      const refs = Object.freeze([page(other), page(code)]);
      const { items, panel } = show(lang, code, [...refs]);
      expect(panel.open).toBe(false);
      expect(items).toHaveLength(2);
      expect(items[0]).toHaveAttribute("data-visa-reference", code);
      expect(items[0]).toHaveTextContent(
        lang === "en" ? "Visa page" : "Halaman visa",
      );
      expect(items[0].querySelector("a")).toHaveAttribute(
        "href",
        page(code).url,
      );
      expect(items[1]).not.toHaveAttribute("data-visa-reference");
      expect(items[1]).toHaveTextContent(
        lang === "en" ? "Related reference" : "Referensi terkait",
      );
      expect(items[1].querySelector("a")).toHaveAttribute(
        "href",
        page(other).url,
      );
    },
  );
  it.each([
    ["E30", false],
    ["E30A", true],
  ] as const)(
    "leaves every reference in context for %s or specialist review",
    (code, special) => {
      const { panel } = show(lang, code, undefined, undefined, special);
      expect(panel.querySelectorAll("a")).toHaveLength(2);
      expect(panel.querySelectorAll("[data-visa-reference]")).toHaveLength(0);
      expect(
        panel.textContent?.match(
          lang === "en" ? /Related reference/g : /Referensi terkait/g,
        ),
      ).toHaveLength(2);
    },
  );
  it("shows both dates on demand, separate from a legal effective-date claim", () => {
    const { panel } = show(lang);
    const label =
      lang === "en" ? "Show source dates" : "Tampilkan tanggal sumber";
    const dates = lang === "en" ? /last checked/i : /terakhir diperiksa/i;
    const toggle = within(panel).getByRole("button", {
      name: label,
      hidden: true,
    });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const text = panel.querySelectorAll("li")[0].textContent;
    expect(text).toMatch(dates);
    expect(text).toMatch(/1 (June|Juni) 2025/);
    expect(text).toMatch(/15 (December|Desember) 2026/);
    expect(text).not.toMatch(/in force since|berlaku sejak/i);
    expect(panel.querySelectorAll(".oracle-print-only")).toHaveLength(0);
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(panel.querySelector(".oracle-print-only")).toHaveTextContent(dates);
  });
  it("links both official register entries for the law pair, without reusing the failed directory", () => {
    const record = {
      ...page("E30B"),
      authority: "PRIMARY_LAW",
      title: "UU 6/2011 jo. UU 63/2024 tentang Keimigrasian",
      id: "e76bf823-2b36-522f-b2f7-e51eb7715e44",
      url: national + "/id/visa-kunjungan/",
    };
    const { panel } = show(lang, "E30B", [record]);
    const links = [...panel.querySelectorAll("a")];
    expect(links.map((a) => a.href)).toEqual([
      "https://peraturan.bpk.go.id/Details/39140/uu-no-6-tahun-2011",
      "https://peraturan.bpk.go.id/Details/304897/uu-no-63-tahun-2024",
    ]);
    expect(links[0]).toHaveTextContent(/6\/2011/);
    expect(links[1]).toHaveTextContent(/63\/2024/);
    expect(panel).toHaveTextContent(
      lang === "en" ? "5 May 2011" : "5 Mei 2011",
    );
    expect(panel).toHaveTextContent(
      lang === "en" ? "17 October 2024" : "17 Oktober 2024",
    );
    expect(panel).toHaveTextContent(record.title);
    expect(panel).not.toHaveTextContent(
      /Current|Terkini|last checked|terakhir diperiksa/i,
    );
    const history = lang === "en" ? /Record checked/ : /Catatan diperiksa/;
    expect(panel.querySelector(".oracle-print-only")).toHaveTextContent(
      history,
    );
    fireEvent.click(within(panel).getByRole("button"));
    expect(panel).toHaveTextContent(history);
    expect(panel).not.toHaveTextContent(
      /Current|Terkini|last checked|terakhir diperiksa/i,
    );
    expect(panel.querySelectorAll("[data-visa-reference]")).toHaveLength(0);
  });
  it.each(["CURRENT", "STALE", "UNKNOWN"] as const)(
    "separates the unavailable page from the record in print and on screen (%s)",
    (freshness) => {
      const record = {
        ...page("E30B"),
        freshness,
        observedAtIso: "2027-01-03T08:20:00Z",
        id: "e76bf823-2b36-522f-b2f7-e51eb7715e44",
        url: national + "/id/visa-kunjungan/",
      };
      const { panel } = show(lang, "E30B", [record]);
      const toggle = within(panel).getByRole("button");
      for (const expanded of [false, true]) {
        if (expanded) fireEvent.click(toggle);
        const chip = panel.querySelector(".oracle-source-freshness");
        expect(chip).toHaveAttribute(
          "data-freshness",
          freshness === "STALE" ? "stale" : "archived",
        );
        expect(chip).toHaveTextContent(
          lang === "en" ? /original record/i : /catatan asli/i,
        );
        expect(chip).toHaveClass("oracle-source-freshness");
        expect(chip?.classList.contains("oracle-print-only")).toBe(!expanded);
        if (freshness === "UNKNOWN")
          expect(chip).toHaveTextContent(/unknown|tidak diketahui/i);
        if (freshness === "STALE")
          expect(chip).toHaveTextContent(
            /check the original record again|periksa kembali/i,
          );
        expect(panel).toHaveTextContent(/29 (December|Desember) 2026/);
        expect(panel).toHaveTextContent(/3 (January|Januari) 2027/);
        expect(panel).not.toHaveTextContent(
          /Current|Terkini|Previous check|Pemeriksaan sebelumnya|Check status unknown|Status pemeriksaan tidak diketahui/i,
        );
      }
    },
  );
  it("keeps the law title but identifies the retired visit URL", () => {
    const law = {
      ...page("E30B"),
      title: "Immigration law",
      id: "e76bf823-2b36-522f-b2f7-e51eb7715e44",
      url: national + "/id/visa-kunjungan/",
    };
    const { panel } = show(lang, "E30B", [law]);
    expect(panel).toHaveTextContent(law.title);
    expect(panel).toHaveTextContent(
      lang === "en" ? "Page unavailable" : "Halaman tidak tersedia",
    );
    expect(panel.querySelector("a")).toBeNull();
  });
});

it.each([
  { primary: false },
  { freshness: "STALE" as const },
  { freshness: "UNKNOWN" as const },
  { url: page("E30A").url },
  { title: "Programme (E30B) and school (E30A)" },
  { title: "Higher education" },
  { url: page("E30B").url + "?other=E30A" },
  { url: national + "/id/detail-visa/e30bc-visa" },
  { url: national + "/wna/daftar-visa-indonesia/E30B" },
])("keeps ambiguous or stale links in context for %o", (patch) => {
  const { items } = show("en", "E30B", [{ ...page("E30B"), ...patch }]);
  expect(items[0]).toHaveTextContent("Related reference");
  expect(items[0]).not.toHaveAttribute("data-visa-reference");
});
it("requires a join to the actual candidate, not just a matching title", () => {
  const { items } = show("en", "E30B", [page("E30B")], ["notice-only"]);
  expect(items[0]).toHaveTextContent("Related reference");
});
