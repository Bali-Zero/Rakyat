import { navigation, routeTitles } from "./navigation";

/**
 * Every internal rail item must name its page: an href without a routeTitles
 * entry makes getRouteTitle() in (workspace)/layout.tsx and the headers fall
 * back to the generic "Workspace" (that is how `/obligations` first shipped).
 */
const SECTION_TITLES = [
  "DESK",
  "CLIENT WORK",
  "COMPLIANCE",
  "COMPANY",
  "WORKSPACE",
  "ADMIN",
];

const internalHrefs = navigation
  .flatMap((section) => section.items)
  .filter((item) => !item.external)
  .map((item) => item.href);

describe("navigation — the workspace rail sections", () => {
  it("finds the six section titles, in order (the probe can produce a positive)", () => {
    expect(navigation.map((section) => section.title)).toEqual(SECTION_TITLES);
  });

  it("every internal href has a routeTitles entry", () => {
    expect(internalHrefs.filter((href) => !routeTitles[href])).toEqual([]);
  });

  it("/obligations names the page instead of falling back to Workspace", () => {
    expect(routeTitles["/obligations"]).toBe("Obligations");
  });

  it("no href appears twice on the rail", () => {
    const all = navigation.flatMap((s) => s.items.map((i) => i.href));
    expect(new Set(all).size).toBe(all.length);
  });

  it("ADMIN is the last section and every item in it is admin-only", () => {
    const admin = navigation[navigation.length - 1];
    expect(admin.title).toBe("ADMIN");
    expect(admin.items.every((item) => item.access === "admin")).toBe(true);
    expect(admin.items.slice(0, 2).map((item) => item.href)).toEqual([
      "/second-home",
      "/garuda-voa",
    ]);
  });

  it("GUILT: the missing-routeTitle detector fires on a planted href without an entry", () => {
    const planted = internalHrefs
      .concat("/planted-route-with-no-title")
      .filter((href) => !routeTitles[href]);
    expect(planted).toEqual(["/planted-route-with-no-title"]);
  });
});
