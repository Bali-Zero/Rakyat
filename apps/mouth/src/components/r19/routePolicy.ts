/**
 * Public presentation boundary. Tools keep their existing theme; property
 * readers and the property landing are included by their exact route shape.
 *
 * `/property/eligibility` (the tool) moved to R19 2026-09-28 (owner decision,
 * spec-property-check.md) — its own layout now mounts `R19Presentation`.
 * `/property` (the static (blog) landing page) now uses the R19 skin.
 */
const editorialCategories = new Set([
  "visas",
  "business",
  "taxes",
  "property",
  "living",
  "trends",
  "immigration",
  "lifestyle",
  "tech",
  "tax",
  "tax-legal",
  "digital-nomad",
  "bali-news",
]);

export function isR19Route(pathname: string): boolean {
  const path = pathname.replace(/\/+$/, "") || "/";
  if (
    [
      "/",
      "/id",
      "/id/kbli",
      "/it",
      "/it/kbli",
      "/ru",
      "/ru/kbli",
      "/fr",
      "/fr/kbli",
      "/news",
      "/team",
      "/v",
      "/contact",
      "/services",
      "/privacy",
      "/terms",
      "/cookies",
      "/about",
      "/careers",
      "/press",
    ].includes(path)
  )
    return true;
  const parts = path.split("/").filter(Boolean);
  if (parts[0] === "services" && parts.length === 2) return true;
  if (
    parts.length === 3 &&
    ((["id", "it"].includes(parts[0]) &&
      parts[1] === "services" &&
      ["company", "visa", "tax"].includes(parts[2])) ||
      (["id", "it", "fr", "ru"].includes(parts[0]) &&
        parts[1] === "services" &&
        parts[2] === "property"))
  )
    return true;
  if (
    parts.length === 3 &&
    ["fr", "ru"].includes(parts[0]) &&
    parts[1] === "services" &&
    parts[2] === "company"
  )
    return true;
  if (parts[0] === "v" && parts.length === 2) return true;
  if (
    parts.length === 3 &&
    ["id", "fr", "it", "ru"].includes(parts[0]) &&
    editorialCategories.has(parts[1])
  )
    return true;
  if (!editorialCategories.has(parts[0])) return false;
  if (["/taxes/gap"].includes(path)) return false;
  // /<category>, /<category>/<slug> and the later pages /<category>/page/<n>
  return parts.length <= 2 || (parts.length === 3 && parts[1] === "page");
}
