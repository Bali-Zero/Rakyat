"use client";

import React, { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import {
  ArrowLeft,
  User,
  Mail,
  Phone,
  Loader2,
  Building2,
  Globe,
  CreditCard,
  Calendar,
  MapPin,
  Tag,
  UserCheck,
  Briefcase,
  MessageSquare,
  ChevronDown,
  Check,
  X,
  Upload,
  Camera,
  PenLine,
} from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { duplicateCompanyNameWarning } from "@/lib/api/crm/duplicate-company-name";
import {
  duplicatePhoneDetail,
  type ExistingClient,
} from "@/lib/api/crm/duplicate-phone";
import { DuplicatePhoneNotice } from "@/components/crm/DuplicatePhoneNotice";
import type { CreateClientParams } from "@/lib/api/crm/crm.types";
import { logger } from "@/lib/logger";
import { useToast } from "@/components/ui/toast";
import {
  COMMON_NATIONALITIES,
  WRITABLE_CLIENT_STATUSES,
  LEAD_SOURCES,
  SERVICE_INTERESTS,
} from "@/lib/api/crm/crm.types";
import {
  createClientSchema,
  flattenErrors,
  type CreateClientInput,
} from "@/lib/api/crm/crm.schemas";
import { cropToSquareBlob } from "@/lib/utils/imageResize";
import { useTeamMemberOptions } from "@/hooks/useTeamMembers";
import PassportScanSection from "./components/PassportScanSection";

export default function NewClientPage() {
  const router = useRouter();
  const { error: toastError } = useToast();
  const { options: teamMemberOptions } = useTeamMemberOptions();
  const [entryMode, setEntryMode] = useState<"choosing" | "scan" | "form">(
    "choosing",
  );
  const [isLoading, setIsLoading] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  // Set when create is refused because the phone already belongs to a client.
  const [existingClient, setExistingClient] = useState<ExistingClient | null>(
    null,
  );
  // The (phone, whatsapp) pair the API refused with 409 duplicate_phone,
  // exactly as SENT. "Create anyway" confirms this pair, never a newer one.
  const [refusedPhone, setRefusedPhone] = useState<{
    phone: string;
    whatsapp: string;
  } | null>(null);
  // The pair staff confirmed with "Create anyway". It outlives one answer only,
  // the company-name warning, where nothing was created. Any other answer ends
  // it: kept longer, the next request would skip the phone check that stops a
  // second copy of the client just created.
  const [confirmedPhone, setConfirmedPhone] = useState<{
    phone: string;
    whatsapp: string;
  } | null>(null);
  // The company name the same-name warning was shown for: sent again, it is confirmed.
  const [warnedCompany, setWarnedCompany] = useState<string | null>(null);
  const [activeSection, setActiveSection] = useState<
    "basic" | "personal" | "crm"
  >("basic");
  const [passportFile, setPassportFile] = useState<string | null>(null);
  const [passportMimeType, setPassportMimeType] = useState("image/jpeg");
  const [ocrApplied, setOcrApplied] = useState(false);
  // The avatar travels as BYTES, never as an inline data: URI in the create
  // payload. The client id doesn't exist until createClient resolves, so the
  // upload happens right after it — same shape as the passport scan below.
  // `avatarPreview` is a local object URL for display only; it is never sent.
  const [avatarFile, setAvatarFile] = useState<File | null>(null);
  const [avatarPreview, setAvatarPreview] = useState<string>("");
  const [formData, setFormData] = useState<CreateClientInput>({
    full_name: "",
    email: "",
    phone: "",
    whatsapp: "",
    company_name: "",
    nationality: "",
    passport_number: "",
    passport_expiry: "",
    date_of_birth: "",
    birthplace: "",
    gender: undefined,
    notes: "",
    status: "lead",
    client_type: "individual",
    assigned_to: "",
    tags: [],
    address: "",
    lead_source: undefined,
    service_interest: [],
  });

  // Sync whatsapp with phone if not set
  useEffect(() => {
    if (formData.phone && !formData.whatsapp) {
      setFormData((prev) => ({ ...prev, whatsapp: prev.phone }));
    }
  }, [formData.phone, formData.whatsapp]);

  const handleSubmit = async (e?: React.FormEvent, phoneConfirmed = false) => {
    e?.preventDefault();
    // A confirmed resubmit keeps the notice up (button disabled) until the
    // answer arrives; a normal submit drops it — it returns on another 409.
    if (!phoneConfirmed) {
      setFieldErrors({});
      setExistingClient(null);
      setRefusedPhone(null);
    }

    // Validate with Zod schema
    const result = createClientSchema.safeParse(formData);
    if (!result.success) {
      const errors = flattenErrors(result.error);
      setFieldErrors(errors);

      // Navigate to the tab containing the first error
      const firstField = result.error.issues[0]?.path[0] as string;
      const personalFields = [
        "nationality",
        "date_of_birth",
        "passport_number",
        "passport_expiry",
        "notes",
      ];
      const crmFields = [
        "status",
        "lead_source",
        "assigned_to",
        "service_interest",
      ];
      if (personalFields.includes(firstField)) {
        setActiveSection("personal");
      } else if (crmFields.includes(firstField)) {
        setActiveSection("crm");
      } else {
        setActiveSection("basic");
      }
      return;
    }

    setIsLoading(true);
    // The pair as it will be SENT: a 409 confirms against this, never
    // against what happens to be in the form when "Create anyway" is clicked.
    const sentPair = {
      phone: result.data.phone ?? "",
      whatsapp: result.data.whatsapp ?? "",
    };
    const isSentPair = (
      pair: { phone: string; whatsapp: string } | null,
    ): pair is { phone: string; whatsapp: string } =>
      pair !== null &&
      pair.phone === sentPair.phone &&
      pair.whatsapp === sentPair.whatsapp;
    // "Create anyway" counts only while the form still holds the refused pair.
    // How long the consent lasts: see confirmedPhone above.
    const confirmPair =
      phoneConfirmed && isSentPair(refusedPhone) ? refusedPhone : null;
    if (confirmPair) setConfirmedPhone(confirmPair);
    const allowDuplicatePhone =
      confirmPair !== null || isSentPair(confirmedPhone);
    try {
      const user = await api.getProfile();
      if (!user?.email) {
        throw new Error("User email not available");
      }
      // Clean up empty arrays — validated data is already clean
      const cleanData: CreateClientParams = {
        ...result.data,
        tags: result.data.tags?.length ? result.data.tags : undefined,
        service_interest: result.data.service_interest?.length
          ? result.data.service_interest
          : undefined,
        ...(warnedCompany !== null && warnedCompany === formData.company_name
          ? { allow_duplicate_company_name: true }
          : {}),
        ...(allowDuplicatePhone ? { allow_duplicate_phone: true } : {}),
      };
      const newClient = await api.crm.createClient(cleanData, user.email);
      // Created: the consent is spent and its notice goes, although the page
      // stays up until the uploads and the navigation are over.
      setConfirmedPhone(null);
      setRefusedPhone(null);
      setExistingClient(null);
      setFieldErrors({});

      // Upload the avatar now that the client has an id. A failure here must not
      // lose the client that was just created — warn and carry on, the photo can
      // be added later from the client page.
      if (avatarFile) {
        try {
          await api.crm.uploadClientAvatar(newClient.id, avatarFile);
        } catch (err) {
          logger.error(
            "Avatar upload failed after client creation",
            { component: "NewClientPage", action: "uploadClientAvatar" },
            err instanceof Error ? err : new Error(String(err)),
          );
          toastError(
            "Photo upload failed",
            "Client created, but the photo could not be uploaded. You can add it from the client page.",
          );
        }
      }

      // Upload passport scan if OCR was used
      if (passportFile) {
        const scan = await uploadPassportWithRetry(newClient.id);
        if (!scan.uploaded) {
          toastError(
            "Passport upload failed",
            scan.reason
              ? `Client created, but the passport scan was not saved: ${scan.reason.replace(/\.$/, "")}. You can upload it later from the client page.`
              : "Client created but passport scan could not be uploaded. You can upload it later from the client page.",
          );
        }
      }

      router.push(`/clients/${newClient.id}`);
    } catch (error) {
      const nameWarning = duplicateCompanyNameWarning(error);
      if (nameWarning) {
        setWarnedCompany(formData.company_name ?? "");
        setFieldErrors({ _form: nameWarning });
        // The phone consent (confirmedPhone) survives: only the notice goes.
        setExistingClient(null);
        return;
      }
      // The client may have been saved although the answer was lost.
      setConfirmedPhone(null);
      logger.error(
        "Failed to create client",
        { component: "NewClientPage", action: "createClient" },
        error instanceof Error ? error : new Error(String(error)),
      );

      // Extract error message from various error formats
      let errorMessage = "Failed to create client";

      if (error instanceof Error) {
        errorMessage = error.message;
        if (error.message.includes('{"')) {
          try {
            const parsed = JSON.parse(error.message);
            errorMessage = parsed.detail || parsed.message || error.message;
          } catch {
            // Not JSON, use message as-is
          }
        }
      } else if (typeof error === "object" && error !== null) {
        const errObj = error as Record<string, unknown>;
        errorMessage =
          (errObj.detail as string) ||
          (errObj.message as string) ||
          "Unknown error";
      }

      const duplicate = duplicatePhoneDetail(error);
      if (duplicate) {
        errorMessage = duplicate.message || "This phone is already registered.";
        setExistingClient(duplicate.existing);
        setRefusedPhone(sentPair);
      } else {
        setExistingClient(null);
      }

      setFieldErrors({ _form: errorMessage });
    } finally {
      setIsLoading(false);
    }
  };

  const birthplaceEditedRef = useRef(false);
  const scanFlowRef = useRef(0);
  const appliedFlowRef = useRef(-1);

  const handleChange = (
    e: React.ChangeEvent<
      HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement
    >,
  ) => {
    const { name, value } = e.target;
    if (name === "birthplace") birthplaceEditedRef.current = true;
    // Prevent double "+" prefix on phone/whatsapp fields
    const cleanValue =
      (name === "phone" || name === "whatsapp") && value.startsWith("++")
        ? "+" + value.replace(/^\++/, "")
        : value;
    setFormData((prev) => ({ ...prev, [name]: cleanValue }));
    // Another number withdraws the "Create anyway" consent and hides the
    // notice: it names the existing client of the number that was refused.
    if (name === "phone" || name === "whatsapp") {
      setExistingClient(null);
      setRefusedPhone(null);
      setConfirmedPhone(null);
    }
    // Clear error for this field on change. The form-level text goes only with the
    // phone notice: a company-name warning stays readable.
    const hidesPhoneNotice =
      existingClient !== null && (name === "phone" || name === "whatsapp");
    if (fieldErrors[name] || hidesPhoneNotice) {
      setFieldErrors((prev) => {
        const next = { ...prev };
        delete next[name];
        if (hidesPhoneNotice) delete next._form;
        return next;
      });
    }
  };

  const toggleServiceInterest = (value: string) => {
    setFormData((prev) => ({
      ...prev,
      service_interest: prev.service_interest?.includes(value)
        ? prev.service_interest.filter((v) => v !== value)
        : [...(prev.service_interest || []), value],
    }));
  };

  const handleAvatarUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    // Validate file type
    if (!file.type.startsWith("image/")) {
      toastError("Invalid file", "Please select an image file.");
      return;
    }

    // Validate file size (max 2MB)
    if (file.size > 2 * 1024 * 1024) {
      toastError("File too large", "Image size must be less than 2MB.");
      return;
    }

    try {
      // Crop to square and resize to 400x400px, keeping BYTES (not a base64
      // data: URI): they go to storage via POST /clients/{id}/avatar once the
      // client exists. avatar_url must never be an inline blob — the backend
      // rejects it, and a persisted one blocks every later edit of the client.
      const resizedBlob = await cropToSquareBlob(file, 400, 0.85);
      const uploadFile = new File([resizedBlob], "avatar.jpg", {
        type: resizedBlob.type || "image/jpeg",
      });
      setAvatarFile(uploadFile);
      setAvatarPreview((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return URL.createObjectURL(resizedBlob);
      });
      logger.debug("Avatar processed", {
        component: "NewClientPage",
        action: "handleAvatarUpload",
      });
    } catch (error) {
      logger.error(
        "Failed to process image",
        { component: "NewClientPage", action: "handleAvatarUpload" },
        error instanceof Error ? error : new Error(String(error)),
      );
      toastError(
        "Image processing failed",
        "Failed to process image. Please try again.",
      );
    }
  };

  const removeAvatar = () => {
    setAvatarFile(null);
    setAvatarPreview((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return "";
    });
  };

  const handleOcrFieldsConfirmed = (
    fields: Partial<CreateClientInput>,
    file: string,
    mimeType: string,
  ) => {
    setFormData((prev) => ({ ...prev, ...fields }));
    setPassportFile(file);
    setPassportMimeType(mimeType);
    setOcrApplied(true);
    appliedFlowRef.current = scanFlowRef.current;
    // Clear field errors for OCR-filled fields
    setFieldErrors((prev) => {
      const next = { ...prev };
      for (const key of Object.keys(fields)) {
        delete next[key];
      }
      return next;
    });
    // Move to form — start at Basic Info so user sees pre-filled name
    setEntryMode("form");
    setActiveSection("basic");
  };

  // The birthplace can land after the user applied the scan: fill it only
  // if the field is still empty, never over something typed in the meantime.
  const handleBirthplaceRead = (birthplace: string) => {
    if (birthplaceEditedRef.current) return;
    if (appliedFlowRef.current !== scanFlowRef.current) return;
    setFormData((prev) => (prev.birthplace ? prev : { ...prev, birthplace }));
  };

  const handleOcrDiscarded = () => {
    birthplaceEditedRef.current = false;
    scanFlowRef.current += 1;
    setPassportFile(null);
    setOcrApplied(false);
    setEntryMode("form");
    setActiveSection("basic");
  };

  const uploadPassportWithRetry = async (
    clientId: number,
  ): Promise<{ uploaded: boolean; reason?: string }> => {
    if (!passportFile) return { uploaded: true };

    // A PDF scan is stored as a PDF; photos keep the historical .jpg name.
    const isPdf = passportMimeType === "application/pdf";
    const delays = [2000, 4000, 8000];
    for (let i = 0; i < delays.length; i++) {
      await new Promise((r) => setTimeout(r, delays[i]));
      try {
        await api.crm.uploadDocumentBase64(clientId, {
          file: passportFile,
          file_name: `passport_${formData.full_name?.replace(/\s/g, "_") || "scan"}.${isPdf ? "pdf" : "jpg"}`,
          ...(isPdf ? { mime_type: "application/pdf" } : {}),
          document_type: "passport",
          document_category: "personal",
          expiry_date: formData.passport_expiry || undefined,
        });
        return { uploaded: true };
      } catch (err) {
        const status = err instanceof ApiError ? err.statusCode : 0;
        const message = err instanceof Error ? err.message : "";
        // An earlier try was saved and only its answer was lost.
        if (status === 409 && message.startsWith("Duplicate file:")) {
          return { uploaded: true };
        }
        logger.warn("Passport upload attempt failed", {
          component: "NewClientPage",
          metadata: { attempt: i + 1, status },
        });
        // A refusal of this scan stays the same however often it is sent. Not
        // so 408, 429 and 409: the API answers 409 also when Drive does not
        // answer while the new client's folder is being made.
        if (
          status >= 400 &&
          status < 500 &&
          ![408, 409, 429].includes(status)
        ) {
          // "HTTP 413" is the client's stand-in for an answer without a reason.
          return /^HTTP \d+$/.test(message)
            ? { uploaded: false }
            : { uploaded: false, reason: message };
        }
      }
    }
    return { uploaded: false };
  };

  const FieldError = ({ field }: { field: string }) => {
    const msg = fieldErrors[field];
    if (!msg) return null;
    return <p className="text-xs text-[var(--state-danger)] mt-1">{msg}</p>;
  };

  const inputClass =
    "w-full pl-10 pr-4 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground)] placeholder:text-[var(--foreground-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/50 transition-all";
  const inputErrorClass =
    "w-full pl-10 pr-4 py-2.5 rounded-lg border border-[var(--state-danger)] bg-[var(--background-elevated)] text-[var(--foreground)] placeholder:text-[var(--foreground-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--state-danger)]/50 transition-all";
  const selectClass =
    "w-full pl-10 pr-4 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/50 appearance-none cursor-pointer transition-all";
  const labelClass =
    "text-sm font-medium text-[var(--foreground)] mb-1.5 block";

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex items-center gap-4">
        <Link href="/clients">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Go back to clients list"
          >
            <ArrowLeft className="w-5 h-5" />
          </Button>
        </Link>
        <div className="flex-1">
          <h1 className="text-2xl font-bold text-[var(--foreground)]">
            New Client
          </h1>
          <p className="text-sm text-[var(--foreground-muted)]">
            Add a new client to the CRM
          </p>
        </div>
      </div>

      {/* Step 0: Entry Mode Chooser */}
      {entryMode === "choosing" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mt-4">
          <button
            type="button"
            onClick={() => {
              scanFlowRef.current += 1;
              birthplaceEditedRef.current = false;
              setEntryMode("scan");
            }}
            className="group rounded-2xl border-2 border-dashed border-[var(--border)] bg-[var(--background-secondary)] p-8 text-center hover:border-[var(--accent)] hover:bg-[var(--accent)]/5 transition-all"
          >
            <Camera className="w-12 h-12 mx-auto mb-4 text-[var(--accent)] group-hover:scale-110 transition-transform" />
            <h3 className="text-lg font-semibold text-[var(--foreground)] mb-2">
              Scan Passport
            </h3>
            <p className="text-sm text-[var(--foreground-muted)]">
              Upload a passport photo or PDF and auto-fill client details with
              AI
            </p>
            <span className="inline-block mt-4 text-xs text-[var(--accent)] font-medium px-3 py-1 rounded-full bg-[var(--accent)]/10">
              Recommended
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              setEntryMode("form");
              setActiveSection("basic");
            }}
            className="group rounded-2xl border-2 border-dashed border-[var(--border)] bg-[var(--background-secondary)] p-8 text-center hover:border-[var(--foreground-muted)] hover:bg-[var(--background-elevated)] transition-all"
          >
            <PenLine className="w-12 h-12 mx-auto mb-4 text-[var(--foreground-muted)] group-hover:scale-110 transition-transform" />
            <h3 className="text-lg font-semibold text-[var(--foreground)] mb-2">
              Manual Entry
            </h3>
            <p className="text-sm text-[var(--foreground-muted)]">
              Fill in client details step by step
            </p>
            <span className="inline-block mt-4 text-xs text-[var(--foreground-muted)] font-medium px-3 py-1 rounded-full bg-[var(--background-elevated)]">
              Classic
            </span>
          </button>
        </div>
      )}

      {/* Step 0b: Passport Scan Mode (full screen) */}
      {entryMode === "scan" && (
        <div className="mt-4">
          <PassportScanSection
            onFieldsConfirmed={handleOcrFieldsConfirmed}
            onDiscarded={handleOcrDiscarded}
            onBirthplaceRead={handleBirthplaceRead}
          />
        </div>
      )}

      {/* Step 1+: Form (after choosing entry mode) */}
      {entryMode === "form" && (
        <>
          {/* Section Tabs */}
          <div className="flex gap-2 border-b border-[var(--border)] pb-2">
            {[
              { key: "basic", label: "Basic Info", icon: User },
              { key: "personal", label: "Personal Details", icon: CreditCard },
              { key: "crm", label: "CRM Settings", icon: Briefcase },
            ].map(({ key, label, icon: Icon }) => (
              <button
                key={key}
                type="button"
                onClick={() => setActiveSection(key as typeof activeSection)}
                className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all ${
                  activeSection === key
                    ? "bg-[var(--accent)] text-white"
                    : "text-[var(--foreground-muted)] hover:bg-[var(--background-elevated)]"
                }`}
              >
                <Icon className="w-4 h-4" />
                {label}
                {key === "basic" && ocrApplied && (
                  <span className="ml-1 text-xs text-[var(--state-success)] font-normal">
                    *
                  </span>
                )}
              </button>
            ))}
          </div>

          {/* Form */}
          <form onSubmit={handleSubmit} className="space-y-6">
            {/* Form-level error */}
            {fieldErrors._form &&
              (existingClient ? (
                <DuplicatePhoneNotice
                  message={fieldErrors._form}
                  existing={existingClient}
                >
                  {/* No Cancel: the form stays open anyway. The button only
                      confirms the pair that was refused — changing phone or
                      whatsapp withdraws the consent and hides this notice. */}
                  <div className="mt-3">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={isLoading}
                      onClick={() => handleSubmit(undefined, true)}
                    >
                      Create anyway
                    </Button>
                  </div>
                </DuplicatePhoneNotice>
              ) : (
                <div className="rounded-lg border border-[color-mix(in_srgb,var(--state-danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--state-danger)_10%,transparent)] p-4 text-sm text-[var(--state-danger)]">
                  {fieldErrors._form}
                </div>
              ))}

            {/* Basic Info Section */}
            {activeSection === "basic" && (
              <div className="rounded-xl border border-[var(--border)] bg-[var(--background-secondary)] p-6 space-y-5">
                <h3 className="text-lg font-semibold text-[var(--foreground)] flex items-center gap-2">
                  <User className="w-5 h-5 text-[var(--accent)]" />
                  Contact Information
                </h3>

                {/* Avatar Upload */}
                <div className="flex items-center gap-6 pb-4 border-b border-[var(--border)]">
                  <div className="relative">
                    <div className="w-24 h-24 rounded-full overflow-hidden border-2 border-[var(--border)] bg-[var(--background-elevated)] flex items-center justify-center">
                      {avatarPreview ? (
                        <img
                          src={avatarPreview}
                          alt="Avatar preview"
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <User className="w-12 h-12 text-[var(--foreground-muted)]" />
                      )}
                    </div>
                    {avatarPreview && (
                      <button
                        type="button"
                        onClick={removeAvatar}
                        aria-label="Remove avatar"
                        className="absolute -top-1 -right-1 w-6 h-6 rounded-full bg-[var(--state-danger)] text-white flex items-center justify-center hover:opacity-90 transition-opacity"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  <div className="flex-1">
                    <label className={labelClass}>Client Photo</label>
                    <p className="text-xs text-[var(--foreground-muted)] mb-2">
                      Upload a profile picture (max 2MB)
                    </p>
                    <label className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[var(--accent)] text-white hover:bg-[var(--accent)]/90 transition-colors cursor-pointer">
                      <Upload className="w-4 h-4" />
                      {avatarPreview ? "Change Photo" : "Upload Photo"}
                      <input
                        type="file"
                        accept="image/*"
                        aria-label="Upload client photo"
                        onChange={handleAvatarUpload}
                        className="hidden"
                      />
                    </label>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  {/* Full Name */}
                  <div className="md:col-span-2">
                    <label className={labelClass}>
                      Full Name{" "}
                      <span className="text-[var(--state-danger)]">*</span>
                    </label>
                    <div className="relative">
                      <User className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <input
                        name="full_name"
                        value={formData.full_name}
                        onChange={handleChange}
                        required
                        type="text"
                        className={
                          fieldErrors.full_name ? inputErrorClass : inputClass
                        }
                        placeholder="John Doe"
                      />
                    </div>
                    <FieldError field="full_name" />
                  </div>

                  {/* Email */}
                  <div>
                    <label className={labelClass}>Email</label>
                    <div className="relative">
                      <Mail className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <input
                        name="email"
                        value={formData.email}
                        onChange={handleChange}
                        type="email"
                        className={
                          fieldErrors.email ? inputErrorClass : inputClass
                        }
                        placeholder="john@example.com"
                      />
                    </div>
                    <FieldError field="email" />
                  </div>

                  {/* Phone */}
                  <div>
                    <label className={labelClass}>Phone</label>
                    <div className="relative">
                      <Phone className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <input
                        name="phone"
                        value={formData.phone}
                        onChange={handleChange}
                        type="tel"
                        className={inputClass}
                        placeholder="+62 812 3456 7890"
                      />
                    </div>
                  </div>

                  {/* WhatsApp */}
                  <div>
                    <label className={labelClass}>WhatsApp</label>
                    <div className="relative">
                      <MessageSquare className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--accent-whatsapp)]" />
                      <input
                        name="whatsapp"
                        value={formData.whatsapp}
                        onChange={handleChange}
                        type="tel"
                        className={inputClass}
                        placeholder="Same as phone or different"
                      />
                    </div>
                  </div>

                  {/* Client Type */}
                  <div>
                    <label className={labelClass}>Client Type</label>
                    <div className="relative">
                      <Building2 className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <select
                        name="client_type"
                        value={formData.client_type}
                        onChange={handleChange}
                        className={selectClass}
                      >
                        <option value="individual">Individual</option>
                        <option value="company">Company</option>
                      </select>
                      <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                    </div>
                  </div>

                  {/* Company Name (conditional) */}
                  {formData.client_type === "company" && (
                    <div className="md:col-span-2">
                      <label className={labelClass}>Company Name</label>
                      <div className="relative">
                        <Building2 className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                        <input
                          name="company_name"
                          value={formData.company_name}
                          onChange={handleChange}
                          type="text"
                          className={
                            fieldErrors.company_name
                              ? inputErrorClass
                              : inputClass
                          }
                          placeholder="PT Example Indonesia"
                        />
                      </div>
                      <FieldError field="company_name" />
                    </div>
                  )}

                  {/* Address */}
                  <div className="md:col-span-2">
                    <label className={labelClass}>Address</label>
                    <div className="relative">
                      <MapPin className="absolute left-3 top-3 w-4 h-4 text-[var(--foreground-muted)]" />
                      <textarea
                        name="address"
                        value={formData.address}
                        onChange={handleChange}
                        rows={2}
                        className="w-full pl-10 pr-4 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground)] placeholder:text-[var(--foreground-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/50 resize-none"
                        placeholder="Jl. Example No. 123, Seminyak, Bali"
                      />
                    </div>
                  </div>
                </div>

                <div className="flex justify-end pt-4">
                  <Button
                    type="button"
                    onClick={() => setActiveSection("personal")}
                    className="gap-2"
                  >
                    Next: Personal Details
                    <ChevronDown className="w-4 h-4 rotate-[-90deg]" />
                  </Button>
                </div>
              </div>
            )}

            {/* Personal Details Section */}
            {activeSection === "personal" && (
              <div className="rounded-xl border border-[var(--border)] bg-[var(--background-secondary)] p-6 space-y-5">
                <h3 className="text-lg font-semibold text-[var(--foreground)] flex items-center gap-2">
                  <CreditCard className="w-5 h-5 text-[var(--accent)]" />
                  Personal Details
                </h3>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  {/* Nationality */}
                  <div>
                    <label className={labelClass}>Nationality</label>
                    <div className="relative">
                      <Globe className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <select
                        name="nationality"
                        value={formData.nationality}
                        onChange={handleChange}
                        className={selectClass}
                      >
                        <option value="">Select nationality...</option>
                        {COMMON_NATIONALITIES.map((nat) => (
                          <option key={nat} value={nat}>
                            {nat}
                          </option>
                        ))}
                        <option value="other">Other</option>
                      </select>
                      <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                    </div>
                  </div>

                  {/* Date of Birth */}
                  <div>
                    <label className={labelClass}>Date of Birth</label>
                    <div className="relative">
                      <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <input
                        name="date_of_birth"
                        value={formData.date_of_birth}
                        onChange={handleChange}
                        type="date"
                        className={
                          fieldErrors.date_of_birth
                            ? inputErrorClass
                            : inputClass
                        }
                      />
                    </div>
                    <FieldError field="date_of_birth" />
                  </div>

                  {/* Birthplace */}
                  <div>
                    <label className={labelClass}>Birthplace</label>
                    <div className="relative">
                      <MapPin className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <input
                        name="birthplace"
                        value={formData.birthplace ?? ""}
                        onChange={handleChange}
                        type="text"
                        className={inputClass}
                        placeholder="City, country"
                      />
                    </div>
                  </div>

                  {/* Passport Number */}
                  <div>
                    <label className={labelClass}>Passport Number</label>
                    <div className="relative">
                      <CreditCard className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <input
                        name="passport_number"
                        value={formData.passport_number}
                        onChange={handleChange}
                        type="text"
                        className={inputClass}
                        placeholder="AB1234567"
                      />
                    </div>
                  </div>

                  {/* Passport Expiry */}
                  <div>
                    <label className={labelClass}>Passport Expiry</label>
                    <div className="relative">
                      <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <input
                        name="passport_expiry"
                        value={formData.passport_expiry}
                        onChange={handleChange}
                        type="date"
                        className={
                          fieldErrors.passport_expiry
                            ? inputErrorClass
                            : inputClass
                        }
                      />
                    </div>
                    <FieldError field="passport_expiry" />
                  </div>

                  {/* Notes */}
                  <div className="md:col-span-2">
                    <label className={labelClass}>Notes</label>
                    <textarea
                      name="notes"
                      value={formData.notes}
                      onChange={handleChange}
                      rows={3}
                      className="w-full px-4 py-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-elevated)] text-[var(--foreground)] placeholder:text-[var(--foreground-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/50 resize-none"
                      placeholder="Additional notes about the client..."
                    />
                  </div>
                </div>

                <div className="flex justify-between pt-4">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setActiveSection("basic")}
                    className="gap-2"
                  >
                    <ChevronDown className="w-4 h-4 rotate-90" />
                    Back
                  </Button>
                  <Button
                    type="button"
                    onClick={() => setActiveSection("crm")}
                    className="gap-2"
                  >
                    Next: CRM Settings
                    <ChevronDown className="w-4 h-4 rotate-[-90deg]" />
                  </Button>
                </div>
              </div>
            )}

            {/* CRM Settings Section */}
            {activeSection === "crm" && (
              <div className="rounded-xl border border-[var(--border)] bg-[var(--background-secondary)] p-6 space-y-5">
                <h3 className="text-lg font-semibold text-[var(--foreground)] flex items-center gap-2">
                  <Briefcase className="w-5 h-5 text-[var(--accent)]" />
                  CRM Settings
                </h3>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  {/* Status */}
                  <div>
                    <label className={labelClass}>Status</label>
                    <div className="relative">
                      <Tag className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <select
                        name="status"
                        value={formData.status}
                        onChange={handleChange}
                        className={selectClass}
                      >
                        {WRITABLE_CLIENT_STATUSES.map((status) => (
                          <option key={status.value} value={status.value}>
                            {status.label}
                          </option>
                        ))}
                      </select>
                      <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                    </div>
                  </div>

                  {/* Lead Source */}
                  <div>
                    <label className={labelClass}>Lead Source</label>
                    <div className="relative">
                      <Globe className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <select
                        name="lead_source"
                        value={formData.lead_source || ""}
                        onChange={handleChange}
                        className={selectClass}
                      >
                        <option value="">Select source...</option>
                        {LEAD_SOURCES.map((source) => (
                          <option key={source.value} value={source.value}>
                            {source.label}
                          </option>
                        ))}
                      </select>
                      <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                    </div>
                  </div>

                  {/* Assigned To */}
                  <div>
                    <label className={labelClass}>Assigned To</label>
                    <div className="relative">
                      <UserCheck className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)]" />
                      <select
                        name="assigned_to"
                        value={formData.assigned_to}
                        onChange={handleChange}
                        className={selectClass}
                      >
                        <option value="">Unassigned</option>
                        {teamMemberOptions.map((member) => (
                          <option key={member.value} value={member.value}>
                            {member.label}
                          </option>
                        ))}
                      </select>
                      <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--foreground-muted)] pointer-events-none" />
                    </div>
                  </div>

                  {/* Service Interest */}
                  <div className="md:col-span-2">
                    <label className={labelClass}>Service Interest</label>
                    <div className="flex flex-wrap gap-2 mt-1">
                      {SERVICE_INTERESTS.map((service) => {
                        const isSelected = formData.service_interest?.includes(
                          service.value,
                        );
                        return (
                          <button
                            key={service.value}
                            type="button"
                            onClick={() => toggleServiceInterest(service.value)}
                            className={`px-3 py-1.5 rounded-full text-sm font-medium transition-all flex items-center gap-1.5 ${
                              isSelected
                                ? "bg-[var(--accent)] text-white"
                                : "bg-[var(--background-elevated)] text-[var(--foreground-muted)] hover:bg-[var(--background-elevated)]/80"
                            }`}
                          >
                            {isSelected ? (
                              <Check className="w-3.5 h-3.5" />
                            ) : (
                              <span className="w-3.5 h-3.5" />
                            )}
                            {service.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>

                <div className="flex justify-between pt-4 border-t border-[var(--border)]">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setActiveSection("personal")}
                    className="gap-2"
                  >
                    <ChevronDown className="w-4 h-4 rotate-90" />
                    Back
                  </Button>
                  <div className="flex gap-3">
                    <Link href="/clients">
                      <Button
                        variant="outline"
                        type="button"
                        disabled={isLoading}
                      >
                        Cancel
                      </Button>
                    </Link>
                    <Button
                      className="bg-[var(--accent)] hover:bg-[var(--accent)]/90 text-white min-w-[140px]"
                      type="submit"
                      disabled={isLoading || !formData.full_name}
                    >
                      {isLoading ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                      ) : (
                        <>
                          <Check className="w-4 h-4 mr-2" />
                          Create Client
                        </>
                      )}
                    </Button>
                  </div>
                </div>
              </div>
            )}

            {/* Quick Summary Card */}
            <div className="rounded-xl border border-[var(--border)] bg-[var(--background-secondary)]/50 p-4">
              <h4 className="text-sm font-medium text-[var(--foreground-muted)] mb-3">
                Summary
              </h4>
              <div className="flex flex-wrap gap-3 text-sm">
                {formData.full_name && (
                  <span className="px-2 py-1 rounded bg-[var(--background-elevated)] text-[var(--foreground)]">
                    {formData.full_name}
                  </span>
                )}
                {formData.status && (
                  <span
                    className={`px-2 py-1 rounded ${
                      formData.status === "lead" ||
                      formData.status === "prospect"
                        ? "bg-[color-mix(in_srgb,var(--state-info)_20%,transparent)] text-[var(--state-info)]"
                        : formData.status === "active"
                          ? "bg-[color-mix(in_srgb,var(--state-success)_20%,transparent)] text-[var(--state-success)]"
                          : "bg-[color-mix(in_srgb,var(--bz-text-2)_20%,transparent)] text-[var(--bz-text-2)]"
                    }`}
                  >
                    {
                      WRITABLE_CLIENT_STATUSES.find(
                        (s) => s.value === formData.status,
                      )?.label
                    }
                  </span>
                )}
                {formData.nationality && (
                  <span className="px-2 py-1 rounded bg-[var(--background-elevated)] text-[var(--foreground)]">
                    {formData.nationality}
                  </span>
                )}
                {formData.assigned_to && (
                  <span className="px-2 py-1 rounded bg-[var(--accent)]/20 text-[var(--accent)]">
                    →{" "}
                    {teamMemberOptions.find(
                      (m) => m.value === formData.assigned_to,
                    )?.label ?? formData.assigned_to.split("@")[0]}
                  </span>
                )}
                {formData.service_interest &&
                  formData.service_interest.length > 0 && (
                    <span className="px-2 py-1 rounded bg-[color-mix(in_srgb,var(--bz-neon-purple)_20%,transparent)] text-[var(--bz-neon-purple)]">
                      {formData.service_interest.length} service(s)
                    </span>
                  )}
              </div>
            </div>
          </form>
        </>
      )}
    </div>
  );
}
