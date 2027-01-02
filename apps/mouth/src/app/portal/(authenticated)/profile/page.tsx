"use client";

/**
 * Portal Profile — shareholder's personal information.
 *
 * WS3 slice 7 (GARUDA Day Edition, 2026-07-24): day-theme token alignment,
 * mirroring slices 1-4. Masthead = copper rule + Cormorant serif
 * (--font-serif) in --tx-pure; surfaces read --bz-card / --bz-border +
 * concept .panel shadow; passport/expiry state colors read the semantic
 * --state-* tokens (WS2 operative-light AA overrides) via color-mix tints;
 * the birthday celebration keeps its bright gradient (theme-agnostic
 * decorative one-off) but its TEXT reads --state-warning (#fbbf24 was
 * ~1.6:1 on paper). Gender badge (bg-blue-500/bg-pink-500) is a decorative
 * theme-agnostic one-off, left as-is. No hardcoded hexes.
 */

import React, { useEffect, useRef, useState } from "react";
import {
  User,
  Mail,
  Phone,
  MapPin,
  Calendar,
  Globe,
  AlertTriangle,
  AlertCircle,
  CreditCard,
  Lock,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { logger } from "@/lib/logger";
import { Button } from "@/components/ui/button";
import type {
  PortalProfile,
  PortalProfileIdentity,
  UpdateProfileRequest,
} from "@/lib/api/portal/portal.types";

// ============================================================================
// ALERT UTILITIES (same as workspace)
// ============================================================================

type PassportAlertLevel = "ok" | "warning" | "critical" | "expired";

// Counted in calendar days (30 to a month), like the chip beside the date: on
// its last day a passport is still valid.
const passportAlertLevel = (daysLeft: number | null): PassportAlertLevel => {
  if (daysLeft === null) return "ok";
  if (daysLeft < 0) return "expired";
  if (daysLeft < 9 * 30) return "critical";
  if (daysLeft < 14 * 30) return "warning";
  return "ok";
};

const isBirthdayToday = (dateOfBirth: string | undefined): boolean => {
  if (!dateOfBirth) return false;
  const today = new Date();
  const dob = new Date(dateOfBirth);
  return (
    today.getDate() === dob.getDate() && today.getMonth() === dob.getMonth()
  );
};

import { formatDate } from "@/lib/utils/format-date";
import { deadlineDays } from "@/lib/portal/deadline-days";
import { useLanguage } from "@/hooks/useLanguage";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import {
  maskDateOfBirth,
  maskPassportNumber,
} from "@/lib/portal/identity-mask";
import {
  formatLocalizedLongSpan,
  formatTemplate,
  isSingularLongSpan,
  usePortalCopy,
  type PortalCopy,
} from "@/lib/portal/i18n";

// ============================================================================
// IDENTITY MASKING
// ============================================================================

// The passport number and date of birth used to render in full on every
// visit, readable by anyone looking at the screen. They now load masked and
// the client reveals each one on purpose; nothing is remembered between loads.
// Mask rules live in @/lib/portal/identity-mask (shared with the Family page).

function RevealToggle({
  label,
  revealed,
  onToggle,
  copy,
}: {
  label: string;
  revealed: boolean;
  onToggle: () => void;
  copy: PortalCopy;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-pressed={revealed}
      aria-label={formatTemplate(
        revealed ? copy.profile.hideFieldAria : copy.profile.showFieldAria,
        { field: label.toLowerCase() },
      )}
      className="text-xs font-medium underline-offset-2 hover:underline"
      style={{ color: "var(--bz-text-2)" }}
    >
      {revealed ? copy.profile.hide : copy.profile.show}
    </button>
  );
}

// ============================================================================
// DAY THEME PRIMITIVES (GARUDA Day Edition, WS3)
// ============================================================================

// Theme surface: token card + concept .panel shadow (soft navy on paper,
// near-invisible on dark). Was the dark-only rgba(30,30,35,0.7) glass.
const PROFILE_CARD_STYLE = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
  boxShadow: "0 14px 34px rgba(22, 33, 58, 0.07)",
  backdropFilter: "blur(24px)",
} as const;

// Passport validity tones — semantic --state-* tokens with color-mix tints
// (the previous rgba(16,185,129,…) / rgba(245,158,11,…) / rgba(239,68,68,…)
// tints were dark-grade and failed AA on paper). Border sits at 30-35% mix
// so the hairline reads on both themes.
type StateTone = "success" | "warning" | "danger";

const STATE_TONE_STYLES: Record<
  StateTone,
  { token: string; bg: string; border: string; well: string }
> = {
  success: {
    token: "var(--state-success)",
    bg: "color-mix(in srgb, var(--state-success) 6%, transparent)",
    border: "color-mix(in srgb, var(--state-success) 30%, transparent)",
    well: "color-mix(in srgb, var(--state-success) 12%, transparent)",
  },
  warning: {
    token: "var(--state-warning)",
    bg: "color-mix(in srgb, var(--state-warning) 6%, transparent)",
    border: "color-mix(in srgb, var(--state-warning) 30%, transparent)",
    well: "color-mix(in srgb, var(--state-warning) 12%, transparent)",
  },
  danger: {
    token: "var(--state-danger)",
    bg: "color-mix(in srgb, var(--state-danger) 8%, transparent)",
    border: "color-mix(in srgb, var(--state-danger) 35%, transparent)",
    well: "color-mix(in srgb, var(--state-danger) 15%, transparent)",
  },
};

const toneForAlertLevel = (level: PassportAlertLevel): StateTone =>
  level === "ok" ? "success" : level === "warning" ? "warning" : "danger";

// Day masthead: copper rule + Cormorant serif headline per concept
// (--font-serif, wired on <html>); Inter everywhere else.
function ProfileMasthead() {
  const copy = usePortalCopy();
  return (
    <section>
      <div
        aria-hidden="true"
        className="w-14 h-[3px] rounded-sm mb-4 bg-[var(--bz-copper)]"
      />
      <h1
        className="text-2xl font-semibold tracking-tight text-[var(--tx-pure)]"
        style={{ fontFamily: "var(--font-serif)" }}
      >
        {copy.profile.title}
      </h1>
      <p className="text-sm text-[var(--tx-secondary)] mt-1">
        {copy.profile.subtitle}
      </p>
    </section>
  );
}

// ============================================================================
// MAIN COMPONENT
// ============================================================================

export default function ProfilePage() {
  const router = useRouter();
  const { error, info } = useToast();
  const { language } = useLanguage();
  const { formatDate: formatDateLocale, formatDay: formatDayLocale } =
    usePortalDateFormat();
  const copy = usePortalCopy();
  const copyRef = useRef(copy);
  copyRef.current = copy;
  const formatProfileDay = (value: string | undefined | null): string =>
    language === "en"
      ? formatDate(value)
      : formatDayLocale(value, {
          day: "numeric",
          month: "short",
          year: "numeric",
        });
  const [profile, setProfile] = useState<PortalProfile | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isEditing, setIsEditing] = useState(false);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [showPassportNumber, setShowPassportNumber] = useState(false);
  const [showDateOfBirth, setShowDateOfBirth] = useState(false);
  // Full values fetched on the first Show when the API sent them masked.
  const [identity, setIdentity] = useState<PortalProfileIdentity | null>(null);
  const [editData, setEditData] = useState({
    phone: "",
    whatsapp: "",
    address: "",
  });

  useEffect(() => {
    loadProfile();
  }, []);

  const loadProfile = async () => {
    try {
      setIsLoading(true);
      const data = await api.portal.getProfile();
      setProfile(data);
    } catch (err) {
      const is403 =
        (err as Error).message === "Forbidden" ||
        (err as Error).message.includes("HTTP 403");
      const currentCopy = copyRef.current;
      error(
        currentCopy.profile.toastLoadError,
        is403
          ? currentCopy.profile.toastNeedsVerification
          : currentCopy.profile.toastTryLater,
        is403
          ? {
              label: currentCopy.profile.toastContactTeam,
              onClick: () =>
                window.open("https://wa.me/628213454721", "_blank"),
            }
          : {
              label: currentCopy.profile.toastChatTeam,
              onClick: () => router.push("/portal/messages"),
            },
      );
      logger.error("Failed to load portal profile", {}, err as Error);
    } finally {
      setIsLoading(false);
    }
  };

  const toggleReveal = async (
    revealed: boolean,
    setRevealed: (value: boolean) => void,
  ) => {
    if (revealed) {
      setRevealed(false);
      return;
    }
    if (profile?.identityMasked && !identity) {
      try {
        setIdentity(await api.portal.revealProfileIdentity());
      } catch (err) {
        error(copy.profile.toastRevealError, copy.profile.toastTryAgain);
        logger.error("Failed to reveal portal identity", {}, err as Error);
        return;
      }
    }
    setRevealed(true);
  };

  const handleEdit = () => {
    if (!profile) return;
    setEditData({
      phone: profile.phone || "",
      whatsapp: profile.whatsapp || "",
      address: profile.address || "",
    });
    setSaveNotice(null);
    setIsEditing(true);
  };

  const handleSave = async () => {
    if (!profile) return;
    // Send only what the user changed: an untouched contact is never
    // resubmitted. A stored contact cannot be cleared here (it is a change for
    // the consultant), and that refusal aborts the whole save; a cleared
    // address is sent as "" so it is really cleared.
    const stored = {
      phone: profile.phone || "",
      whatsapp: profile.whatsapp || "",
      address: profile.address || "",
    };
    if (
      (stored.phone && !editData.phone.trim()) ||
      (stored.whatsapp && !editData.whatsapp.trim())
    ) {
      setSaveNotice(copy.profile.contactCannotRemove);
      return;
    }
    setSaveNotice(null);
    const changes: UpdateProfileRequest = {};
    if (editData.phone.trim() && editData.phone !== stored.phone) {
      changes.phone = editData.phone;
    }
    if (editData.whatsapp.trim() && editData.whatsapp !== stored.whatsapp) {
      changes.whatsapp = editData.whatsapp;
    }
    if (editData.address !== stored.address) {
      changes.address = editData.address;
    }
    if (Object.keys(changes).length === 0) {
      setIsEditing(false);
      return;
    }
    try {
      setIsSaving(true);
      const { contactChangeRequested, ...updated } =
        await api.portal.updateProfile(changes);
      setProfile(updated);
      setIsEditing(false);
      if (contactChangeRequested && contactChangeRequested.length > 0) {
        info(copy.profile.contactChangeConfirmed);
      }
    } catch (err) {
      error(copy.profile.toastUpdateError, copy.profile.toastTryAgain);
      logger.error("Failed to update portal profile", {}, err as Error);
    } finally {
      setIsSaving(false);
    }
  };

  if (isLoading) {
    return (
      <div className="space-y-6 animate-in fade-in duration-500">
        <section>
          <div
            className="h-7 w-32 rounded animate-pulse"
            style={{ background: "var(--bz-border)" }}
          />
          <div
            className="h-4 w-52 rounded mt-2 animate-pulse"
            style={{ background: "var(--bz-border)", opacity: 0.5 }}
          />
        </section>
        <div
          className="rounded-xl border p-6 space-y-4 animate-pulse"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <div className="flex items-center gap-4">
            <div
              className="w-16 h-16 rounded-full"
              style={{ background: "var(--bz-border)" }}
            />
            <div className="space-y-2 flex-1">
              <div
                className="h-5 w-40 rounded"
                style={{ background: "var(--bz-border)" }}
              />
              <div
                className="h-4 w-56 rounded"
                style={{ background: "var(--bz-border)", opacity: 0.5 }}
              />
            </div>
          </div>
          {[1, 2, 3, 4].map((i) => (
            <div
              key={i}
              className="h-12 rounded"
              style={{ background: "var(--bz-border)", opacity: 0.4 }}
            />
          ))}
        </div>
      </div>
    );
  }

  if (!profile) {
    return (
      <div className="space-y-6 animate-in fade-in duration-500">
        <ProfileMasthead />
        <section
          className="rounded-xl border border-dashed p-12 text-center"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <User
            className="w-16 h-16 mx-auto mb-4 opacity-30"
            style={{ color: "var(--bz-text-2)" }}
          />
          <h2
            className="text-lg font-semibold"
            style={{ color: "var(--bz-text-2)" }}
          >
            {copy.profile.unableTitle}
          </h2>
          {/* WS3 AA: guidance copy reads --bz-text-2 (7.64:1 on card);
              --bz-text-3 was 3.49:1 — below the 4.5:1 floor. */}
          <p className="text-sm mt-1" style={{ color: "var(--bz-text-2)" }}>
            {copy.profile.unableDesc}
          </p>
        </section>
      </div>
    );
  }

  // Calculate alerts
  const passportDays = deadlineDays(profile.passportExpiry);
  const passportLevel = passportAlertLevel(passportDays);
  const passportTone = STATE_TONE_STYLES[toneForAlertLevel(passportLevel)];
  const isBirthday = profile.identityMasked
    ? Boolean(profile.birthdayToday)
    : isBirthdayToday(profile.dateOfBirth);
  const fullPassportNumber = profile.identityMasked
    ? identity?.passportNumber
    : profile.passportNumber;
  const fullDateOfBirth = profile.identityMasked
    ? identity?.dateOfBirth
    : profile.dateOfBirth;

  return (
    <div className="space-y-6 animate-in fade-in duration-500">
      {/* Header */}
      <ProfileMasthead />

      {/* Profile Card */}
      <section
        className="rounded-xl border p-6 space-y-6"
        style={PROFILE_CARD_STYLE}
      >
        {/* Avatar */}
        <div className="flex flex-col items-center gap-3">
          <div className="relative">
            <div
              className={cn(
                "w-20 h-20 rounded-full flex items-center justify-center transition-all duration-500",
                isBirthday &&
                  "bg-gradient-to-br from-yellow-300 via-amber-300 to-yellow-400 animate-pulse shadow-[0_0_30px_rgba(255,215,0,0.6)]",
              )}
              style={
                !isBirthday
                  ? {
                      background:
                        "color-mix(in srgb, var(--bz-copper) 15%, transparent)",
                    }
                  : {}
              }
            >
              <User
                className={cn(
                  "w-10 h-10 transition-colors",
                  isBirthday ? "text-yellow-700" : "",
                )}
                style={!isBirthday ? { color: "var(--bz-accent-warm)" } : {}}
              />
            </div>
            {/* Birthday Badge */}
            {isBirthday && (
              <div className="absolute -top-1 -right-1 w-8 h-8 bg-red-500 rounded-full flex items-center justify-center text-white text-lg animate-bounce">
                🎂
              </div>
            )}
            {/* Gender Badge */}
            {profile.gender && (
              <div
                className={cn(
                  "absolute -bottom-1 -right-1 w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold border-2",
                  profile.gender === "M"
                    ? "bg-blue-500 text-white"
                    : "bg-pink-500 text-white",
                )}
              >
                {profile.gender}
              </div>
            )}
          </div>
          <div className="text-center">
            <h2 className="text-xl font-bold">{profile.fullName}</h2>
            <p className="text-sm" style={{ color: "var(--bz-text-2)" }}>
              {formatTemplate(copy.profile.memberSince, {
                date: formatDateLocale(profile.memberSince, {
                  month: "long",
                  year: "numeric",
                }),
              })}
            </p>
            {isBirthday && (
              <p
                className="text-sm font-medium mt-1 animate-pulse"
                style={{ color: "var(--state-warning)" }}
              >
                {copy.profile.happyBirthday}
              </p>
            )}
          </div>
        </div>

        {/* Info Fields */}
        <div
          className="space-y-4 pt-4 border-t"
          style={{ borderColor: "var(--bz-border)" }}
        >
          <ProfileField
            icon={Mail}
            label={copy.profile.fields.email}
            value={profile.email || copy.profile.notProvided}
            muted={!profile.email}
            readOnlyLabel={copy.profile.readOnly}
          />
          <ProfileField
            icon={Phone}
            label={copy.profile.fields.phone}
            value={profile.phone || copy.profile.notProvided}
            muted={!profile.phone}
            readOnlyLabel={copy.profile.readOnly}
          />
          <ProfileField
            icon={Phone}
            label={copy.profile.fields.whatsapp}
            value={profile.whatsapp || copy.profile.notProvided}
            muted={!profile.whatsapp}
            readOnlyLabel={copy.profile.readOnly}
          />
          <ProfileField
            icon={Globe}
            label={copy.profile.fields.nationality}
            value={profile.nationality || copy.profile.notProvided}
            muted={!profile.nationality}
            readOnlyLabel={copy.profile.readOnly}
          />

          {/* Date of Birth with Birthday Glow */}
          {profile.dateOfBirth && (
            <div
              className="flex items-start gap-3 p-3 rounded-lg transition-all duration-500"
              style={
                isBirthday
                  ? {
                      background:
                        "color-mix(in srgb, var(--state-warning) 12%, transparent)",
                      boxShadow:
                        "0 0 20px color-mix(in srgb, var(--state-warning) 30%, transparent)",
                    }
                  : {}
              }
            >
              <div
                className="p-2 rounded-md"
                style={
                  isBirthday
                    ? {
                        background:
                          "color-mix(in srgb, var(--state-warning) 20%, transparent)",
                      }
                    : { background: "var(--glass-rim)" }
                }
              >
                <Calendar
                  className="w-4 h-4"
                  style={{
                    color: isBirthday
                      ? "var(--state-warning)"
                      : "var(--bz-text-2)",
                  }}
                />
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <p
                    className="text-xs mb-0.5"
                    style={{ color: "var(--bz-text-2)" }}
                  >
                    {copy.profile.fields.dateOfBirth}
                  </p>
                  <RevealToggle
                    label={copy.profile.fields.dateOfBirth}
                    revealed={showDateOfBirth}
                    onToggle={() =>
                      toggleReveal(showDateOfBirth, setShowDateOfBirth)
                    }
                    copy={copy}
                  />
                </div>
                <p
                  className={cn(
                    "text-sm font-medium break-words",
                    isBirthday && "font-bold",
                  )}
                  style={
                    isBirthday ? { color: "var(--state-warning)" } : undefined
                  }
                >
                  {showDateOfBirth && fullDateOfBirth
                    ? formatProfileDay(fullDateOfBirth)
                    : maskDateOfBirth(profile.dateOfBirth)}
                  {isBirthday && copy.profile.birthdayTodaySuffix}
                </p>
              </div>
            </div>
          )}

          {/* Passport Number */}
          {profile.passportNumber && (
            <ProfileField
              icon={CreditCard}
              label={copy.profile.fields.passportNumber}
              value={
                showPassportNumber && fullPassportNumber
                  ? fullPassportNumber
                  : maskPassportNumber(profile.passportNumber)
              }
              readOnlyLabel={copy.profile.readOnly}
              action={
                <RevealToggle
                  label={copy.profile.fields.passportNumber}
                  revealed={showPassportNumber}
                  onToggle={() =>
                    toggleReveal(showPassportNumber, setShowPassportNumber)
                  }
                  copy={copy}
                />
              }
            />
          )}

          {/* Passport Expiry with Alert */}
          {profile.passportExpiry && (
            <div
              className={cn(
                "flex items-start gap-3 p-3 rounded-lg border",
                passportLevel === "critical" && "animate-pulse",
              )}
              style={{
                background: passportTone.bg,
                borderColor: passportTone.border,
              }}
            >
              <div
                className="p-2 rounded-md"
                style={{ background: passportTone.well }}
              >
                {passportLevel === "ok" ? (
                  <Calendar
                    className="w-4 h-4"
                    style={{ color: passportTone.token }}
                  />
                ) : (
                  <AlertTriangle
                    className="w-4 h-4"
                    style={{ color: passportTone.token }}
                  />
                )}
              </div>
              <div className="flex-1 min-w-0">
                <p
                  className="text-xs mb-0.5"
                  style={{ color: "var(--bz-text-2)" }}
                >
                  {copy.profile.fields.passportExpiry}
                </p>
                <p
                  className="text-sm font-medium break-words"
                  style={{ color: passportTone.token }}
                >
                  {formatProfileDay(profile.passportExpiry)}
                  {(() => {
                    const days = passportDays;
                    if (days === null) return null;
                    const chipTone: StateTone =
                      days <= 0
                        ? "danger"
                        : days <= 270
                          ? "warning"
                          : "success";
                    const chipText =
                      days < 0
                        ? (() => {
                            const absDays = Math.abs(days);
                            return formatTemplate(
                              absDays === 1
                                ? copy.home.expiredAgoOne
                                : copy.home.expiredAgo,
                              { n: absDays },
                            );
                          })()
                        : days === 0
                          ? copy.home.expiresToday
                          : days <= 365
                            ? formatTemplate(
                                days === 1
                                  ? copy.profile.passportDaysLeftOne
                                  : copy.profile.passportDaysLeft,
                                { n: days },
                              )
                            : formatTemplate(
                                isSingularLongSpan(days)
                                  ? copy.profile.passportSpanLeftOne
                                  : copy.profile.passportSpanLeft,
                                {
                                  span: formatLocalizedLongSpan(
                                    days,
                                    copy,
                                    language,
                                  ),
                                },
                              );
                    return (
                      <span
                        className="ml-2 text-[10px] px-1.5 py-0.5 rounded-full font-semibold"
                        style={{
                          background: STATE_TONE_STYLES[chipTone].well,
                          color: STATE_TONE_STYLES[chipTone].token,
                        }}
                      >
                        {chipText}
                      </span>
                    );
                  })()}
                </p>
                {/* Alert Messages */}
                {passportLevel === "warning" && (
                  <p
                    className="mt-1 text-xs"
                    style={{ color: "var(--state-warning)" }}
                  >
                    <AlertCircle className="w-3 h-3 inline mr-1" />
                    {copy.profile.passportWarning}
                  </p>
                )}
                {passportLevel === "critical" && (
                  <p
                    className="mt-1 text-xs font-medium"
                    style={{ color: "var(--state-danger)" }}
                  >
                    <AlertCircle className="w-3 h-3 inline mr-1" />
                    {copy.profile.passportCritical}
                  </p>
                )}
                {passportLevel === "expired" && (
                  <p
                    className="mt-1 text-xs font-bold"
                    style={{ color: "var(--state-danger)" }}
                  >
                    <AlertCircle className="w-3 h-3 inline mr-1" />
                    {copy.profile.passportExpired}
                  </p>
                )}
              </div>
            </div>
          )}

          {profile.address && (
            <ProfileField
              icon={MapPin}
              label={copy.profile.fields.address}
              value={profile.address}
              readOnlyLabel={copy.profile.readOnly}
            />
          )}
        </div>
      </section>

      {!isEditing ? (
        <section className="flex justify-end">
          <Button variant="outline" onClick={handleEdit}>
            {copy.profile.editProfile}
          </Button>
        </section>
      ) : (
        <section
          className="space-y-4 rounded-xl border p-6"
          style={PROFILE_CARD_STYLE}
        >
          <h2 className="text-lg font-semibold">{copy.profile.editProfile}</h2>
          <div className="space-y-3">
            <div>
              <label
                htmlFor="edit-phone"
                className="text-xs mb-1 block"
                style={{ color: "var(--bz-text-2)" }}
              >
                {copy.profile.fields.phone}
              </label>
              <input
                id="edit-phone"
                type="tel"
                value={editData.phone}
                onChange={(e) =>
                  setEditData((prev) => ({ ...prev, phone: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg border text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
                style={{
                  background: "var(--glass-rim)",
                  borderColor: "var(--bz-border)",
                  color: "var(--bz-text-1)",
                }}
              />
            </div>
            <div>
              <label
                htmlFor="edit-whatsapp"
                className="text-xs mb-1 block"
                style={{ color: "var(--bz-text-2)" }}
              >
                {copy.profile.fields.whatsapp}
              </label>
              <input
                id="edit-whatsapp"
                type="tel"
                value={editData.whatsapp}
                onChange={(e) =>
                  setEditData((prev) => ({ ...prev, whatsapp: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg border text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
                style={{
                  background: "var(--glass-rim)",
                  borderColor: "var(--bz-border)",
                  color: "var(--bz-text-1)",
                }}
              />
            </div>
            <div>
              <label
                htmlFor="edit-address"
                className="text-xs mb-1 block"
                style={{ color: "var(--bz-text-2)" }}
              >
                {copy.profile.fields.address}
              </label>
              <textarea
                id="edit-address"
                value={editData.address}
                onChange={(e) =>
                  setEditData((prev) => ({ ...prev, address: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg border text-sm min-h-[80px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
                style={{
                  background: "var(--glass-rim)",
                  borderColor: "var(--bz-border)",
                  color: "var(--bz-text-1)",
                }}
              />
            </div>
          </div>
          {saveNotice && (
            <p
              role="alert"
              className="text-sm"
              style={{ color: "var(--bz-text-2)" }}
            >
              {saveNotice}
            </p>
          )}
          <div className="flex gap-2 justify-end">
            <Button
              variant="outline"
              onClick={() => setIsEditing(false)}
              disabled={isSaving}
            >
              {copy.profile.cancel}
            </Button>
            <Button onClick={handleSave} disabled={isSaving}>
              {isSaving ? copy.profile.saving : copy.profile.saveChanges}
            </Button>
          </div>
        </section>
      )}
    </div>
  );
}

// ============================================================================
// SUB-COMPONENTS
// ============================================================================

function ProfileField({
  icon: Icon,
  label,
  value,
  muted,
  action,
  readOnlyLabel = "read-only",
}: {
  icon: React.ElementType;
  label: string;
  value: string;
  muted?: boolean;
  action?: React.ReactNode;
  readOnlyLabel?: string;
}) {
  return (
    <div
      className="flex items-start gap-3 group"
      aria-label={`${label}: ${value} (${readOnlyLabel})`}
    >
      <div
        className="p-2 rounded-md backdrop-blur-sm shadow-sm"
        style={{ background: "var(--glass-rim)" }}
      >
        <Icon
          className="w-4 h-4"
          style={{ color: muted ? "var(--bz-text-3)" : "var(--bz-text-2)" }}
        />
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-1">
          <p className="text-xs mb-0.5" style={{ color: "var(--bz-text-2)" }}>
            {label}
          </p>
          <Lock
            className="w-2.5 h-2.5 opacity-0 group-hover:opacity-30 transition-opacity"
            style={{ color: "var(--bz-text-3)" }}
          />
          {action}
        </div>
        <p
          className={cn(
            "text-sm break-words",
            muted ? "italic" : "font-medium",
          )}
          /* WS3 AA: muted small text reads --bz-text-2 (7.64:1 on card);
             --bz-text-3 is 3.49:1 — below the 4.5:1 floor, so it survives
             only on the icon (3:1 non-text) where it passes. Italic keeps
             the muted signal. */
          style={muted ? { color: "var(--bz-text-2)" } : undefined}
        >
          {value}
        </p>
      </div>
    </div>
  );
}
