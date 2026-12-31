// Public-shell simulations only. Keep the historical schema fixture intact.
import {
  makeVisaOracleResponse as historical,
  TEST_NOW as historicalTime,
} from "./visa-oracle-test-fixture";
import windows from "./source-windows.generated.json";
export { TEST_PRODUCT_ID, TEST_SOURCE_ID } from "./visa-oracle-test-fixture";

export const TEST_NOW = "2026-12-29T04:00:00Z";
export function makeVisaOracleResponse(
  state: Parameters<typeof historical>[0] = "SUPPORTED_CANDIDATES",
  at: string = TEST_NOW,
  sequence = 39,
): ReturnType<typeof historical> {
  const response: ReturnType<typeof historical> = JSON.parse(
    JSON.stringify(historical(state)).replaceAll(historicalTime, at),
  );
  if (response.decision.rule_pack) {
    const row = windows.find((entry) => entry.sequence === sequence);
    if (!row) throw Error("Missing public test window");
    const { rule_pack_id, version, payload_sha256 } = row;
    response.decision.rule_pack = {
      rule_pack_id,
      sequence,
      version,
      payload_sha256,
    };
  }
  for (const source of response.sources)
    source.freshness.reason_code = "SOURCE_FRESHNESS_CURRENT";
  return response;
}
