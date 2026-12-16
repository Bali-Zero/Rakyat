import React from "react";
import { formatIDR, formatIDRCompact } from "../utils/currency";

export interface MoneyProps {
  /** Amount in rupiah. */
  value: number;
  /** Compact "Rp 1,85 jt" instead of full "Rp 1.850.000"; under a million always full. */
  compact?: boolean;
  className?: string;
  style?: React.CSSProperties;
}

/**
 * The one way to render an IDR amount. Wraps the canonical formatters and
 * keeps digits tabular so money columns align.
 */
export function Money({
  value,
  compact = false,
  className,
  style,
}: MoneyProps) {
  return (
    <span
      className={className}
      style={{ fontVariantNumeric: "tabular-nums", ...style }}
    >
      {compact ? formatIDRCompact(value) : formatIDR(value)}
    </span>
  );
}
