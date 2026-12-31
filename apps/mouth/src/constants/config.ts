export const TIMEOUTS = { COPY_FEEDBACK: 2000 } as const; // ms
export const INTERVALS = { AGENTS_REFRESH: 30000 } as const; // ms
export const UI = { MAX_TEXTAREA_HEIGHT: 120 } as const; // px
export const ANIMATION = { FRAMER_DEFAULT: 0.3 } as const; // seconds

export const PAGINATION = {
  /** Default search results limit */
  DEFAULT_SEARCH_LIMIT: 8,

  /** Available search limit options */
  SEARCH_LIMIT_OPTIONS: [5, 8, 10, 20] as const,

  /** Maximum sources to insert in chat */
  MAX_SOURCES_INSERT: 5,

  /** Maximum topics to display */
  MAX_TOPICS_DISPLAY: 6,

  /** Last N messages for context */
  CONTEXT_MESSAGES_COUNT: 10,

  /** Last N alerts to display */
  ALERTS_DISPLAY_COUNT: 10,
} as const;
