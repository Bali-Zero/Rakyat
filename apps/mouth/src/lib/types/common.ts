/**
 * Common TypeScript types to replace `any` usage
 * These types provide better type safety while maintaining flexibility
 */

/**
 * JSON-serializable object (replaces Record<string, any>)
 * Use when you need a flexible object structure that can be serialized
 */
export type JsonObject = Record<string, unknown>;

/**
 * JSON-serializable value (can be object, array, string, number, boolean, null, undefined)
 * Note: undefined is included for optional fields in objects
 */
export type JsonValue =
  string | number | boolean | null | undefined | JsonObject | JsonValue[];

/**
 * Type guard to check if value is an Error
 */
export function isError(value: unknown): value is Error {
  return (
    value instanceof Error ||
    (typeof value === "object" && value !== null && "message" in value)
  );
}

/**
 * Convert unknown error to Error instance
 */
export function toError(error: unknown): Error {
  if (isError(error)) {
    return error;
  }
  if (typeof error === "string") {
    return new Error(error);
  }
  if (typeof error === "object" && error !== null && "message" in error) {
    return new Error(
      String((error as { message?: unknown }).message || "Unknown error"),
    );
  }
  return new Error("Unknown error");
}

/**
 * Metadata object for logging/analytics (replaces Record<string, any>)
 * Allows undefined values for optional fields
 */
export type Metadata = Record<string, JsonValue | undefined>;

/**
 * Properties object for analytics events
 */
export type AnalyticsProperties = Record<
  string,
  string | number | boolean | null | undefined
>;
