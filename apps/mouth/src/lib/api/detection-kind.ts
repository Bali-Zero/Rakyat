/**
 * What the backend sends as `detection_type` is not only "NEW" or "UPDATED": the
 * scraper writes "scraper_auto". Only an exact "UPDATED" is an update; everything
 * else (scraper rows, missing, unknown) is new. Kept in its own module so a page
 * test that auto-mocks the API module still gets the real function.
 */
export type DetectionKind = "NEW" | "UPDATED";

export function detectionKind(t: string | null | undefined): DetectionKind {
  return t === "UPDATED" ? "UPDATED" : "NEW";
}
