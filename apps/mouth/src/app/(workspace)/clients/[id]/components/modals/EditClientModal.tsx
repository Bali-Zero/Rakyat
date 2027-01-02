"use client";

import { clientPhoto } from "@/lib/crm/client-photo";
import { AvatarWithFallback } from "@/components/ui/avatar-with-fallback";
import React, { useEffect, useRef, useState } from "react";
import { User, Upload, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { logger } from "@/lib/logger";
import { Button } from "@/components/ui/button";
import { DuplicatePhoneNotice } from "@/components/crm/DuplicatePhoneNotice";
import {
  duplicatePhoneDetail,
  type ExistingClient,
} from "@/lib/api/crm/duplicate-phone";
import { cropToSquareBlob } from "@/lib/utils/imageResize";
import type { Client } from "@/lib/api/crm/crm.types";
import {
  COMMON_NATIONALITIES,
  WRITABLE_CLIENT_STATUSES,
} from "@/lib/api/crm/crm.types";
import { Modal } from "../Modal";
import { useTeamMemberOptions } from "@/hooks/useTeamMembers";
import { COUNTRY_CODES, extractCountryCode } from "../utils";

/**
 * Static token map for the status picker — one named entry per
 * `WRITABLE_CLIENT_STATUSES` value. Round-4 Q2: the old version built the CSS var
 * name AND the Tailwind class at runtime (`` `var(--${color}-500, #3b82f6)` ``,
 * `` `border-${color}-500/50` ``), which a source-text guard cannot see
 * through and which could resolve to the accent family. Every branch below
 * is a literal token name, never assembled from a variable.
 */
const STATUS_PICKER_TONE: Record<
  (typeof WRITABLE_CLIENT_STATUSES)[number]["value"],
  { border: string; text: string; bg: string }
> = {
  lead: {
    border: "var(--state-info)",
    text: "var(--state-info)",
    bg: "color-mix(in srgb, var(--state-info) 20%, transparent)",
  },
  prospect: {
    border: "var(--state-info)",
    text: "var(--state-info)",
    bg: "color-mix(in srgb, var(--state-info) 20%, transparent)",
  },
  active: {
    border: "var(--state-success)",
    text: "var(--state-success)",
    bg: "color-mix(in srgb, var(--state-success) 20%, transparent)",
  },
  inactive: {
    border: "var(--bz-border)",
    text: "var(--bz-text-2)",
    bg: "transparent",
  },
};

export function EditClientModal({
  client,
  onClose,
  onSave,
}: {
  client: Client;
  onClose: () => void;
  onSave: () => void;
}) {
  const { options: teamMemberOptions } = useTeamMemberOptions();
  // Show what the record holds even when it is outside the pickers: an
  // assignee who is not in the team list, or a status (e.g. "prospect") that
  // is not one of the five buttons. Without this the modal read "Unassigned"
  // and showed no status, so touching a control overwrote a value never seen.
  const initialAssignee = client.assigned_to || "";
  const assigneeIsUnlisted =
    initialAssignee !== "" &&
    !teamMemberOptions.some((m) => m.value === initialAssignee);
  const initialStatus = client.status || "lead";
  const statusIsUnlisted = !WRITABLE_CLIENT_STATUSES.some(
    (s) => s.value === initialStatus,
  );
  const [isSaving, setIsSaving] = useState(false);
  const [isUploadingAvatar, setIsUploadingAvatar] = useState(false);
  // Tracks an explicit "remove photo" so the save can clear the avatar. Uploads
  // persist server-side on their own; the save never re-sends the URL.
  const [avatarRemoved, setAvatarRemoved] = useState(false);
  // Set when PATCH answers 409 duplicate_phone: the save goes through only
  // when staff confirm with "Save anyway" (resends allow_duplicate_phone).
  const [duplicatePhone, setDuplicatePhone] = useState<{
    message: string;
    existing: ExistingClient;
  } | null>(null);
  // Wrapper around the 409 notice, next to the footer buttons. It takes focus
  // (not the "Save anyway" button) so a second Enter can never confirm by
  // accident, and scrolls into view so staff see the confirmation immediately.
  const duplicatePhoneNoticeRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!duplicatePhone) return;
    const node = duplicatePhoneNoticeRef.current;
    if (!node) return;
    node.focus();
    node.scrollIntoView?.({ block: "nearest" });
  }, [duplicatePhone]);
  const [formData, setFormData] = useState({
    full_name: client.full_name || "",
    email: client.email || "",
    phone: client.phone || "",
    whatsapp: client.whatsapp || "",
    company_name: client.company_name || "",
    nationality: client.nationality || "",
    passport_number: client.passport_number || "",
    passport_expiry: client.passport_expiry?.split("T")[0] || "",
    date_of_birth: client.date_of_birth?.split("T")[0] || "",
    address: client.address || "",
    notes: client.notes || "",
    status: client.status || "lead",
    client_type: client.client_type || "individual",
    assigned_to: client.assigned_to || "",
    avatar_url: client.avatar_url || "",
    lead_source: client.lead_source || "",
    // The API stores service_interest as a list; edit it as comma text like
    // tags, and split it back into a list on save.
    service_interest: ([] as string[])
      .concat(client.service_interest || [])
      .join(", "),
    tags: (client.tags || []).join(", "),
  });
  // The phone in the form now. A save holds the phone it sent, and the field
  // stays editable while the request runs.
  const currentPhoneRef = useRef(formData.phone);
  useEffect(() => {
    currentPhoneRef.current = formData.phone;
  }, [formData.phone]);

  const handleAvatarUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    // Validate file type
    if (!file.type.startsWith("image/")) {
      toast.error("Please select an image file");
      return;
    }

    // Validate file size (max 2MB)
    if (file.size > 2 * 1024 * 1024) {
      toast.error("Image size must be less than 2MB");
      return;
    }

    try {
      // Crop to square and resize to 400x400px, then upload to storage so the
      // avatar_url is a URL — never an inline base64 blob (the backend rejects
      // data: URIs on update).
      const resizedBlob = await cropToSquareBlob(file, 400, 0.85);
      const uploadFile = new File([resizedBlob], "avatar.jpg", {
        type: resizedBlob.type || "image/jpeg",
      });
      setIsUploadingAvatar(true);
      const res = await api.crm.uploadClientAvatar(client.id, uploadFile);
      setFormData((prev) => ({ ...prev, avatar_url: res.avatar_url }));
      setAvatarRemoved(false);
      toast.success("Avatar uploaded");
    } catch (error) {
      logger.error(
        "Failed to process/upload image",
        { component: "ClientDetail", action: "processImage" },
        error instanceof Error ? error : new Error(String(error)),
      );
      toast.error("Failed to upload image. Please try again.");
    } finally {
      setIsUploadingAvatar(false);
    }
  };

  const photo = clientPhoto({
    id: client.id,
    avatar_url: formData.avatar_url,
  });
  const removeAvatar = () => {
    setFormData((prev) => ({ ...prev, avatar_url: "" }));
    setAvatarRemoved(true);
  };

  const saveClient = async (allowDuplicatePhone = false) => {
    if (!formData.full_name.trim()) {
      toast.error("Full name is required");
      return;
    }

    // Block saving if client is under 18
    if (formData.date_of_birth) {
      const dob = new Date(formData.date_of_birth);
      const today = new Date();
      const age = Math.floor(
        (today.getTime() - dob.getTime()) / (365.25 * 24 * 60 * 60 * 1000),
      );
      if (age < 18) {
        toast.error(
          `Minor (${age} years old) — under-18 clients must be linked to a parent via Family Members.`,
        );
        return;
      }
    }

    setIsSaving(true);
    try {
      const user = await api.getProfile();
      const requiredFields = ["full_name", "status", "client_type"];
      const updates: Record<string, unknown> = {};
      Object.entries(formData).forEach(([key, value]) => {
        if (key === "tags" || key === "service_interest") {
          const tagsArray = (value as string)
            .split(",")
            .map((t) => t.trim())
            .filter(Boolean);
          if (tagsArray.length > 0) updates[key] = tagsArray;
          return;
        }
        // avatar_url is owned by the dedicated upload endpoint and handled
        // explicitly below — never forwarded through this generic field loop.
        if (key === "avatar_url") return;
        if (
          value !== undefined &&
          value !== null &&
          (value !== "" || requiredFields.includes(key))
        ) {
          updates[key] = value;
        }
      });

      // avatar_url is managed out-of-band: an upload is already persisted to the
      // DB by POST /api/crm/clients/{id}/avatar, so the save must never re-send
      // the URL — it would be redundant, and it would clobber a concurrently
      // changed avatar with the stale value this modal opened with. The only
      // avatar signal this save still owns is an explicit removal.
      //
      // A legacy `data:` URI loaded from the DB is therefore never echoed back:
      // the backend rejects data: URIs on update, which used to fail the whole
      // PATCH and block every edit of pre-#2208 clients (even edits that never
      // touched the photo).
      if (avatarRemoved) {
        updates.avatar_url = "";
      }

      // A stored status no write may set (an older "completed" or "lost") stays
      // shown as current and is not sent back: an edit of any other field would
      // otherwise fail on it.
      if (statusIsUnlisted && updates.status === initialStatus) {
        delete updates.status;
      }

      if (allowDuplicatePhone) {
        updates.allow_duplicate_phone = true;
      }

      await api.crm.updateClient(client.id, updates, user.email);
      onSave();
      onClose();
      toast.success("Client updated");
    } catch (err) {
      const duplicate = duplicatePhoneDetail(err);
      if (duplicate && currentPhoneRef.current !== formData.phone) {
        // The refusal is for a number no longer in the form: "Save anyway"
        // would confirm the new one, which nobody has checked.
        setDuplicatePhone(null);
        toast.error("Client not saved", {
          description:
            "The phone number changed while saving. Press Save Changes again.",
        });
      } else if (duplicate) {
        setDuplicatePhone({
          message: duplicate.message || "This phone is already registered.",
          existing: duplicate.existing,
        });
      } else {
        setDuplicatePhone(null);
        toast.error("Failed to update", {
          description: (err as Error).message,
        });
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await saveClient(false);
  };

  const inputClass =
    "w-full px-4 py-2.5 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-surface)] text-[var(--bz-text-1)] focus:outline-none focus:ring-2 focus:ring-[var(--line-control)] focus:border-[var(--line-control)]";

  return (
    <Modal
      title="Edit Client"
      aria-label="Edit Client"
      onClose={onClose}
      isSaving={isSaving}
      onSave={handleSubmit}
    >
      {/* Avatar Upload */}
      <div className="flex items-center gap-6 pb-6 border-b border-[var(--bz-border)]">
        <div className="relative">
          <div className="w-24 h-24 rounded-full overflow-hidden border-2 border-[var(--bz-border)] bg-[var(--bz-surface)] flex items-center justify-center">
            <AvatarWithFallback
              src={photo}
              alt="Avatar preview"
              className="w-full h-full object-cover"
              fallback={
                formData.status === "lead" ? (
                  <img
                    src="/avatars/default-lead.svg"
                    alt="Default Lead"
                    className="w-full h-full object-cover"
                  />
                ) : formData.status === "active" ? (
                  <img
                    src="/avatars/default-active.svg"
                    alt="Default Active"
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <User className="w-12 h-12 text-[var(--bz-text-2)]" />
                )
              }
            />
          </div>
          {formData.avatar_url && (
            <button
              type="button"
              onClick={removeAvatar}
              aria-label="Remove avatar"
              title="Remove avatar"
              className="absolute -top-1 -right-1 w-6 h-6 rounded-full bg-[var(--bz-card)] border border-[var(--bz-border)] text-[var(--tx-secondary)] flex items-center justify-center hover:text-[var(--tx-pure)] hover:bg-[var(--bz-surface)] transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
        <div className="flex-1">
          <label className="block text-sm font-medium mb-1">Client Photo</label>
          <p className="text-xs text-[var(--bz-text-2)] mb-2">
            Upload a profile picture (max 2MB)
          </p>
          <label
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[var(--bz-sidebar-active-fill)] text-white transition-colors ${
              isUploadingAvatar
                ? "opacity-60 cursor-not-allowed"
                : "hover:bg-[var(--line-control)] cursor-pointer"
            }`}
          >
            <Upload className="w-4 h-4" />
            {isUploadingAvatar
              ? "Uploading…"
              : formData.avatar_url
                ? "Change Photo"
                : "Upload Photo"}
            <input
              type="file"
              accept="image/*"
              aria-label="Upload client photo"
              onChange={handleAvatarUpload}
              disabled={isUploadingAvatar}
              className="hidden"
            />
          </label>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="md:col-span-2">
          <label className="block text-sm font-medium mb-1.5">
            Full Name *
          </label>
          <input
            type="text"
            value={formData.full_name}
            onChange={(e) =>
              setFormData({ ...formData, full_name: e.target.value })
            }
            className={inputClass}
            required
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">Email</label>
          <input
            type="email"
            value={formData.email}
            onChange={(e) =>
              setFormData({ ...formData, email: e.target.value })
            }
            className={inputClass}
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">Phone</label>
          <div className="flex gap-2">
            <select
              value={extractCountryCode(formData.phone).countryCode}
              onChange={(e) => {
                const { localNumber } = extractCountryCode(formData.phone);
                setDuplicatePhone(null);
                setFormData({
                  ...formData,
                  phone: e.target.value + localNumber,
                });
              }}
              className={`${inputClass} !w-[90px] flex-shrink-0`}
            >
              {COUNTRY_CODES.map(({ code, flag }) => (
                <option key={code} value={code}>
                  {flag} {code}
                </option>
              ))}
            </select>
            <input
              type="tel"
              aria-label="Phone number"
              value={extractCountryCode(formData.phone).localNumber}
              onChange={(e) => {
                const { countryCode } = extractCountryCode(formData.phone);
                const digits = e.target.value.replace(/[^\d]/g, "");
                setDuplicatePhone(null);
                setFormData({ ...formData, phone: countryCode + digits });
              }}
              className={`${inputClass} flex-1 min-w-[100px]`}
              placeholder="Phone number"
            />
          </div>
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">
            Nationality
          </label>
          <select
            value={formData.nationality}
            onChange={(e) =>
              setFormData({ ...formData, nationality: e.target.value })
            }
            className={inputClass}
          >
            <option value="">Select...</option>
            {COMMON_NATIONALITIES.map((nat) => (
              <option key={nat} value={nat}>
                {nat}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">
            Passport Number
          </label>
          <input
            type="text"
            value={formData.passport_number}
            onChange={(e) =>
              setFormData({
                ...formData,
                passport_number: e.target.value.toUpperCase(),
              })
            }
            className={inputClass}
            placeholder="e.g. YA123456"
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">
            Passport Expiry
          </label>
          <input
            type="date"
            value={formData.passport_expiry}
            onChange={(e) =>
              setFormData({ ...formData, passport_expiry: e.target.value })
            }
            className={inputClass}
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">
            Date of Birth
          </label>
          <input
            type="date"
            value={formData.date_of_birth}
            onChange={(e) =>
              setFormData({ ...formData, date_of_birth: e.target.value })
            }
            className={inputClass}
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">
            Lead Source
          </label>
          <select
            value={formData.lead_source}
            onChange={(e) =>
              setFormData({ ...formData, lead_source: e.target.value })
            }
            className={inputClass}
          >
            <option value="">Select...</option>
            <option value="website">Website</option>
            <option value="referral">Referral</option>
            <option value="social_media">Social Media</option>
            <option value="whatsapp">WhatsApp</option>
            <option value="telegram">Telegram</option>
            <option value="walk_in">Walk-in</option>
            <option value="event">Event</option>
            <option value="other">Other</option>
          </select>
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">
            Service Interest
          </label>
          <input
            type="text"
            value={formData.service_interest}
            onChange={(e) =>
              setFormData({ ...formData, service_interest: e.target.value })
            }
            className={inputClass}
            placeholder="e.g. PT PMA, KITAS, Tax"
          />
        </div>
        <div className="md:col-span-2">
          <label className="block text-sm font-medium mb-1.5">Address</label>
          <textarea
            rows={2}
            value={formData.address}
            onChange={(e) =>
              setFormData({ ...formData, address: e.target.value })
            }
            className={inputClass}
            placeholder="Full residential or business address"
          />
        </div>
        <div className="md:col-span-2">
          <label className="block text-sm font-medium mb-1.5">Tags</label>
          <input
            type="text"
            value={formData.tags}
            onChange={(e) => setFormData({ ...formData, tags: e.target.value })}
            className={inputClass}
            placeholder="Comma-separated, e.g. VIP, Urgent, Bali"
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1.5">
            Assigned To
          </label>
          <select
            value={formData.assigned_to}
            onChange={(e) =>
              setFormData({ ...formData, assigned_to: e.target.value })
            }
            className={inputClass}
          >
            <option value="">Unassigned</option>
            {assigneeIsUnlisted && (
              <option value={initialAssignee}>
                {initialAssignee} (current)
              </option>
            )}
            {teamMemberOptions.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </div>
        <div className="md:col-span-2">
          <label className="block text-sm font-medium mb-1.5">Status</label>
          <div className="flex gap-2 flex-wrap">
            {statusIsUnlisted && (
              <button
                type="button"
                aria-pressed={formData.status === initialStatus}
                onClick={() =>
                  setFormData({ ...formData, status: initialStatus })
                }
                className="px-3 py-1.5 rounded-full text-sm font-medium transition-all border capitalize"
                style={{
                  borderColor:
                    formData.status === initialStatus
                      ? "var(--bz-border)"
                      : "transparent",
                  backgroundColor: "var(--bz-surface)",
                  color: "var(--bz-text-2)",
                }}
              >
                {initialStatus} (current)
              </button>
            )}
            {WRITABLE_CLIENT_STATUSES.map(({ value, label }) => {
              const tone = STATUS_PICKER_TONE[value];
              const selected = formData.status === value;
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() =>
                    setFormData({
                      ...formData,
                      status: value as Client["status"],
                    })
                  }
                  className="px-3 py-1.5 rounded-full text-sm font-medium transition-all border"
                  style={{
                    borderColor: selected ? tone.border : "transparent",
                    backgroundColor: selected ? tone.bg : "var(--bz-surface)",
                    color: selected ? tone.text : "var(--bz-text-2)",
                  }}
                >
                  {label}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* The 409 confirmation sits directly above the footer's Cancel / Save
          Changes buttons, next to the button the staff member just pressed. */}
      {duplicatePhone && (
        <div ref={duplicatePhoneNoticeRef} tabIndex={-1}>
          <DuplicatePhoneNotice
            message={duplicatePhone.message}
            existing={duplicatePhone.existing}
          >
            <div className="mt-3 flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={isSaving}
                onClick={() => saveClient(true)}
              >
                Save anyway
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={isSaving}
                onClick={() => setDuplicatePhone(null)}
              >
                Keep editing
              </Button>
            </div>
          </DuplicatePhoneNotice>
        </div>
      )}
    </Modal>
  );
}
