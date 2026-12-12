/**
 * CRM Zod Validation Schemas
 *
 * Single source of truth for CRM form validation.
 * Types are derived from these schemas via z.infer<>.
 */

import { z } from "@/lib/zod";

// ============================================
// SHARED ENUMS & CONSTANTS
// ============================================

// The statuses a client write may carry: WRITABLE_CLIENT_STATUSES in crm.types,
// STATUS_VALUES in the backend crm_clients router (anything else is a 422).
export const clientStatusEnum = z.enum([
  "lead",
  "prospect",
  "active",
  "inactive",
]);
export const clientTypeEnum = z.enum(["individual", "company"]);
export const genderEnum = z.enum(["M", "F"]);
export const leadSourceEnum = z.enum([
  "website",
  "whatsapp",
  "referral",
  "social_media",
  "walk_in",
  "other",
]);

// Practice type codes are now loaded dynamically from the backend catalog
// (69 services across 9 categories). Validate as non-empty string.
export const practiceTypeCodeEnum = z
  .string()
  .min(1, "Service type is required");

export const practiceStatusEnum = z.enum([
  "inquiry",
  "quotation_sent",
  "payment_pending",
  "in_progress",
  "completed",
  "cancelled",
  "on_hold",
]);

export const practicePriorityEnum = z.enum(["low", "normal", "high", "urgent"]);

export const familyRelationshipEnum = z.enum([
  "spouse",
  "child",
  "parent",
  "sibling",
  "other",
]);

export const documentCategoryEnum = z.enum([
  "immigration",
  "pma",
  "tax",
  "personal",
  "other",
]);
export const documentStatusEnum = z.enum([
  "pending",
  "received",
  "verified",
  "rejected",
  "expired",
]);

// ============================================
// HELPERS
// ============================================

/** Transforms empty strings to undefined for optional fields */
const emptyToUndefined = z
  .string()
  .optional()
  .transform((v) => (v === "" ? undefined : v));

/** ISO date string (YYYY-MM-DD) — rejects empty strings */
const optionalDate = z
  .string()
  .optional()
  .transform((v) => (v === "" ? undefined : v))
  .pipe(
    z
      .string()
      .regex(/^\d{4}-\d{2}-\d{2}$/, "Invalid date format (YYYY-MM-DD)")
      .optional(),
  );

// ============================================
// CREATE CLIENT
// ============================================

export const createClientSchema = z
  .object({
    full_name: z
      .string()
      .min(2, "Name must be at least 2 characters")
      .max(200, "Name is too long"),
    email: z
      .string()
      .email("Invalid email address")
      .optional()
      .or(z.literal("")),
    phone: emptyToUndefined,
    whatsapp: emptyToUndefined,
    company_name: emptyToUndefined,
    nationality: emptyToUndefined,
    passport_number: emptyToUndefined,
    passport_expiry: optionalDate,
    date_of_birth: optionalDate,
    gender: genderEnum.optional(),
    birthplace: emptyToUndefined,
    notes: emptyToUndefined,
    status: clientStatusEnum.default("lead"),
    client_type: clientTypeEnum.default("individual"),
    assigned_to: emptyToUndefined,
    tags: z.array(z.string()).optional(),
    address: emptyToUndefined,
    lead_source: leadSourceEnum.optional(),
    service_interest: z.array(z.string()).optional(),
    avatar_url: z.string().optional(),
  })
  .superRefine((data, ctx) => {
    // Minor check: block standalone profiles for under-18 (calendar dates)
    if (data.date_of_birth) {
      const [y, m, d] = data.date_of_birth.split("-").map(Number);
      const parsed = new Date(Date.UTC(y, m - 1, d));
      const isRealDate =
        parsed.getUTCFullYear() === y &&
        parsed.getUTCMonth() === m - 1 &&
        parsed.getUTCDate() === d;
      if (!isRealDate) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Invalid date format (YYYY-MM-DD)",
          path: ["date_of_birth"],
        });
      } else {
        const now = new Date();
        const ty = now.getFullYear();
        const tm = now.getMonth() + 1;
        const td = now.getDate();
        if (y * 10000 + m * 100 + d > ty * 10000 + tm * 100 + td) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Date of birth cannot be in the future",
            path: ["date_of_birth"],
          });
        } else {
          let age = ty - y;
          if (tm < m || (tm === m && td < d)) age -= 1;
          if (age < 18) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: `Client is ${age} years old. Minors cannot have a standalone profile — add them as a Family Member instead.`,
              path: ["date_of_birth"],
            });
          }
        }
      }
    }

    // If client_type is company, company_name should be provided
    if (data.client_type === "company" && !data.company_name) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Company name is required for company clients",
        path: ["company_name"],
      });
    }
  });

export type CreateClientInput = z.input<typeof createClientSchema>;
export type CreateClientOutput = z.output<typeof createClientSchema>;

// ============================================
// CREATE PRACTICE
// ============================================

export const createPracticeSchema = z
  .object({
    client_id: z.number().positive("Invalid client ID"),
    // Optional since 2026-09-11: an inquiry may be opened without a service
    // (backend stores it against the `open_inquiry` placeholder type).
    practice_type_code: practiceTypeCodeEnum.optional(),
    status: practiceStatusEnum.default("inquiry"),
    priority: practicePriorityEnum.default("normal"),
    notes: emptyToUndefined,
    // V8b: service name of a Custom practice, trimmed; the page sends it only
    // while the service is `other_custom` (required there, see refine below).
    title: z
      .string()
      .optional()
      .transform((v) => (v === undefined ? undefined : v.trim() || undefined))
      .refine((v) => v === undefined || v.length <= 120, {
        message: "Service name is too long",
      }),
    internal_notes: emptyToUndefined,
    quoted_price: z.number().nonnegative("Price cannot be negative").optional(),
    // Discount (added 2026-05-06, owner Q1=a/Q4=a/Q5=c). Cross-field check
    // below enforces discount_amount < quoted_price (DAI-177) so the form
    // catches a full or over-discount before the backend round-trip.
    discount_amount: z
      .number()
      .nonnegative("Discount cannot be negative")
      .optional(),
    discount_reason: emptyToUndefined,
    start_date: optionalDate,
    family_member_id: z.number().positive().optional(),
  })
  .refine(
    (data) =>
      data.practice_type_code !== "other_custom" ||
      (data.title?.length ?? 0) >= 3 ||
      (data.title?.length ?? 0) > 120,
    { message: "Enter the name of the service", path: ["title"] },
  )
  .refine(
    (data) =>
      !data.discount_amount ||
      data.quoted_price === undefined ||
      data.discount_amount < data.quoted_price,
    {
      message: "Discount harus lebih kecil dari Quoted Price",
      path: ["discount_amount"],
    },
  )
  .refine((data) => !data.discount_amount || data.quoted_price !== undefined, {
    message: "Isi Quoted Price dulu sebelum mengisi Discount",
    path: ["discount_amount"],
  });

export type CreatePracticeInput = z.input<typeof createPracticeSchema>;
export type CreatePracticeOutput = z.output<typeof createPracticeSchema>;

// ============================================
// FAMILY MEMBER
// ============================================

export const createFamilyMemberSchema = z.object({
  full_name: z
    .string()
    .min(2, "Name must be at least 2 characters")
    .max(200, "Name is too long"),
  relationship: familyRelationshipEnum,
  date_of_birth: optionalDate,
  nationality: emptyToUndefined,
  passport_number: emptyToUndefined,
  passport_expiry: optionalDate,
  current_visa_type: emptyToUndefined,
  visa_expiry: optionalDate,
  email: z.string().email("Invalid email address").optional().or(z.literal("")),
  phone: emptyToUndefined,
  notes: emptyToUndefined,
});

export type CreateFamilyMemberInput = z.input<typeof createFamilyMemberSchema>;

// ============================================
// DOCUMENT
// ============================================

export const createDocumentSchema = z.object({
  document_type: z.string().min(1, "Document type is required"),
  document_category: documentCategoryEnum.optional(),
  file_name: emptyToUndefined,
  file_id: emptyToUndefined,
  file_url: z.string().url("Invalid file URL").optional().or(z.literal("")),
  google_drive_file_url: z
    .string()
    .url("Invalid Google Drive URL")
    .optional()
    .or(z.literal("")),
  expiry_date: optionalDate,
  notes: emptyToUndefined,
  family_member_id: z.number().positive().optional(),
  practice_id: z.number().positive().optional(),
});

export type CreateDocumentInput = z.input<typeof createDocumentSchema>;

// ============================================
// VALIDATION HELPERS
// ============================================

/**
 * Extract field-level errors from a ZodError into a flat map.
 * Usage: const errors = flattenErrors(result.error)
 *        errors['full_name'] → 'Name must be at least 2 characters'
 */
export function flattenErrors(error: z.ZodError): Record<string, string> {
  const fieldErrors: Record<string, string> = {};
  for (const issue of error.issues) {
    const path = issue.path.join(".");
    if (path && !fieldErrors[path]) {
      fieldErrors[path] = issue.message;
    }
  }
  return fieldErrors;
}
