"use client";

import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import {
  editorialErrorMessage,
  getEditorialConfig,
  setEditorialContributor,
  setEditorialRates,
  type EditorialConfig,
  type EditorialRates,
} from "@/lib/api/hr/editorial";
import { groupedIdr, memberLabel, parseIdr } from "@/lib/hr/editorial-format";
import { useEditorialAccess } from "@/lib/hr/use-editorial-access";
import {
  BTN_PRIMARY,
  BTN_SECONDARY,
  CARD,
  FIELD,
} from "../../editorial/_components/entry-ui";

const RATE_FIELDS: { key: keyof EditorialRates; label: string }[] = [
  { key: "article_approved", label: "Article · Approved" },
  { key: "carousel_good", label: "Carousel · Good" },
  { key: "carousel_excellent", label: "Carousel · Excellent" },
];

type RateText = Record<keyof EditorialRates, string>;

const rateText = (rates: EditorialRates): RateText => ({
  article_approved: groupedIdr(rates.article_approved),
  carousel_good: groupedIdr(rates.carousel_good),
  carousel_excellent: groupedIdr(rates.carousel_excellent),
});

export function EditorialSettings() {
  const { access } = useEditorialAccess();
  const visible = access.can_review || access.can_configure;
  const [config, setConfig] = useState<EditorialConfig | null>(null);
  const [failed, setFailed] = useState(false);
  const [enabled, setEnabled] = useState<Record<string, boolean>>({});
  const [text, setText] = useState<RateText | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await getEditorialConfig();
      setConfig(data);
      setEnabled(
        Object.fromEntries(
          data.contributors.map((c) => [c.team_member_id, c.enabled]),
        ),
      );
      setText(rateText(data.rates));
      setFailed(false);
    } catch {
      setConfig(null);
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    if (visible) void load();
  }, [visible, load]);

  if (!visible) return null;

  const title = (
    <h2 className="border-b border-[var(--bz-border)] px-5 py-4 text-lg font-semibold text-[var(--bz-text-1)]">
      Editorial Access & Default Rates
    </h2>
  );

  if (!config || !text) {
    return (
      <section className="rounded-2xl border" style={CARD}>
        {title}
        {failed ? (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 p-5 text-sm text-[var(--bz-text-1)]"
          >
            <span>The editorial settings could not be loaded.</span>
            <button
              type="button"
              className={BTN_SECONDARY}
              onClick={() => void load()}
            >
              Retry
            </button>
          </div>
        ) : (
          <p className="p-5 text-sm text-[var(--bz-text-2)]">
            Loading editorial settings…
          </p>
        )}
      </section>
    );
  }

  const writable = config.can_configure;
  const changed = config.contributors.filter(
    (c) => enabled[c.team_member_id] !== c.enabled,
  );
  const parsed = {
    article_approved: parseIdr(text.article_approved),
    carousel_good: parseIdr(text.carousel_good),
    carousel_excellent: parseIdr(text.carousel_excellent),
  };
  const ratesValid = RATE_FIELDS.every((f) => parsed[f.key] !== null);
  const ratesChanged = RATE_FIELDS.some(
    (f) => parsed[f.key] !== config.rates[f.key],
  );
  const dirty = changed.length > 0 || ratesChanged;

  const save = async () => {
    setSaving(true);
    try {
      for (const c of changed) {
        await setEditorialContributor(
          c.team_member_id,
          enabled[c.team_member_id],
        );
      }
      if (ratesChanged) await setEditorialRates(parsed as EditorialRates);
      toast.success("Editorial settings saved");
    } catch (error) {
      toast.error(editorialErrorMessage(error));
    }
    // The writes are separate: show what the server really kept.
    await load();
    setSaving(false);
  };

  return (
    <section
      aria-label="Editorial Access & Default Rates"
      className="rounded-2xl border"
      style={CARD}
    >
      {title}
      <div className="grid gap-6 p-5 lg:grid-cols-2">
        <div>
          <h3 className="mb-2 text-sm font-semibold text-[var(--bz-text-1)]">
            Enabled Editorial Contributors
          </h3>
          {config.contributors.length === 0 && (
            <p className="text-sm text-[var(--bz-text-2)]">
              No active staff with an HR card.
            </p>
          )}
          <ul className="max-h-80 overflow-y-auto">
            {config.contributors.map((c) => {
              const on = enabled[c.team_member_id];
              return (
                <li
                  key={c.team_member_id}
                  className="flex items-center justify-between gap-3 border-t border-[var(--bz-border)] py-2.5 text-sm text-[var(--bz-text-1)]"
                >
                  <span>
                    {memberLabel(c.member_name)}
                    {c.role_label && (
                      <span className="text-[var(--bz-text-2)]">
                        {" "}
                        ({c.role_label})
                      </span>
                    )}
                  </span>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={on}
                    aria-label={`${memberLabel(c.member_name)} can submit editorial entries`}
                    disabled={!writable || saving}
                    onClick={() =>
                      setEnabled((prev) => ({
                        ...prev,
                        [c.team_member_id]: !on,
                      }))
                    }
                    className="relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-50"
                    style={{
                      background: on ? "var(--bz-accent)" : "var(--bz-border)",
                    }}
                  >
                    <span
                      className="absolute top-0.5 h-5 w-5 rounded-full bg-[var(--bz-card)] transition-all"
                      style={{ left: on ? "1.35rem" : "0.15rem" }}
                    />
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
        <div>
          <h3 className="mb-2 text-sm font-semibold text-[var(--bz-text-1)]">
            Default Editorial Bonus Rates{" "}
            <span className="font-normal text-[var(--bz-text-2)]">
              (editable on approval)
            </span>
          </h3>
          {RATE_FIELDS.map((f) => (
            <label
              key={f.key}
              className="flex items-center justify-between gap-3 border-t border-[var(--bz-border)] py-2.5 text-sm text-[var(--bz-text-1)]"
            >
              {f.label}
              <span className="flex items-center gap-2">
                <input
                  inputMode="numeric"
                  aria-label={`${f.label} rate`}
                  aria-invalid={parsed[f.key] === null}
                  readOnly={!writable}
                  disabled={saving}
                  value={text[f.key]}
                  onFocus={(e) => e.target.select()}
                  onChange={(e) =>
                    setText({ ...text, [f.key]: e.target.value })
                  }
                  className="w-32 rounded-xl border px-3 py-1.5 text-right"
                  style={FIELD}
                />
                IDR
              </span>
            </label>
          ))}
          {!ratesValid && (
            <p role="alert" className="text-xs text-[var(--state-danger)]">
              Each rate must be whole rupiah from 1 to 100.000.000.
            </p>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-5">
        <p className="text-xs text-[var(--bz-text-2)]">
          HR admins always see the Editorial Queue inside Bonuses.
          {!writable && " You can view these settings but not change them."}
        </p>
        {writable && (
          <button
            type="button"
            className={BTN_PRIMARY}
            disabled={saving || !dirty || !ratesValid}
            onClick={() => void save()}
          >
            Save Settings
          </button>
        )}
      </div>
    </section>
  );
}
