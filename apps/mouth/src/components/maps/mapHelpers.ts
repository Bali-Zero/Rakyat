import { formatIDRCompact } from "@balizero/core/utils";

export function formatPrice(pricePerAre: number): string {
  if (!pricePerAre || pricePerAre <= 0) return "—";
  return `${formatIDRCompact(pricePerAre)} / are`;
}
