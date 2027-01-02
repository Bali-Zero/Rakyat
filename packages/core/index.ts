// Component exports
export { BZLogo, type BZLogoVariant } from "./components/BZLogo";
export { NavShell, type NavItem } from "./components/NavShell";
export { WhatsAppFAB } from "./components/WhatsAppFAB";
export {
  ProgressRing,
  type ProgressRingProps,
} from "./components/ProgressRing";
export {
  DeadlineBadge,
  type DeadlineBadgeLabels,
  type DeadlineBadgeProps,
} from "./components/DeadlineBadge";
export { FactBadge, type FactBadgeProps } from "./components/FactBadge";
export {
  SystemPulse,
  serviceBadge,
  type SystemPulseProps,
  type SystemPulseService,
} from "./components/SystemPulse";
export {
  ComplianceRadar,
  type ComplianceRadarProps,
  type ComplianceAlert,
} from "./components/ComplianceRadar";
export {
  ThemeProvider,
  ThemeScope,
  useTheme,
  type Theme,
  type Funnel,
} from "./components/ThemeProvider";
export { TrustBand, type TrustBandProps } from "./components/TrustBand";
export { CTAHandoff, type CTAHandoffProps } from "./components/CTAHandoff";
export { FunnelFrame, type FunnelFrameProps } from "./components/FunnelFrame";
export {
  CommandPalette,
  type CommandAction,
} from "./components/CommandPalette";
export { Money, type MoneyProps } from "./components/Money";
export {
  ListPageHeader,
  type ListPageHeaderProps,
} from "./components/ListPageHeader";
export { SearchBox, type SearchBoxProps } from "./components/SearchBox";
export {
  FilterBar,
  FilterSelect,
  type FilterBarProps,
  type FilterSelectProps,
} from "./components/FilterBar";
/**
 * The R19 desk strip vocabulary — the class strings the four list primitives
 * share under `variant="desk"`. Exported so a page can dress a control the
 * primitives do not own (a table head, a row action) in the same idiom
 * instead of inventing a second one.
 */
export {
  DESK_RADIUS,
  DESK_CONTROL_H,
  DESK_SERIF,
  DESK_STRIP,
  DESK_FIELD,
  DESK_PILL,
  DESK_PILL_ON,
  DESK_RULE,
} from "./components/deskStrip";
export {
  StatChips,
  type StatChip,
  type StatChipsProps,
} from "./components/StatChips";
export {
  SubNav,
  type SubNavItem,
  type SubNavProps,
  type SubNavVariant,
} from "./components/SubNav";

// Font exports
export { inter } from "./fonts/inter";

// Utility exports (pre-existing)
export * from "./utils";
export * from "./auth";

// Analytics exports
export * from "./analytics";
export {
  MatterCard,
  type MatterCardProps,
  type MatterType,
} from "./components/MatterCard";
export { ContextPanel, type ContextTab } from "./components/ContextPanel";

// Funnel apps (visa/kbli/tax/zoning interactive apps)
export * from "./components/apps";
export { useFunnelApp } from "./analytics/useFunnelApp";
