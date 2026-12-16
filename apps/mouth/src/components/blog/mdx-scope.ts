import { formatIDR, formatIDRCompact } from "@balizero/core/utils";

// The shared money formatters that article MDX (calculators) may call, so
// content never builds its own K/M/B; both renderers pass it as MDX scope.
export const mdxScope = { formatIDR, formatIDRCompact };
