"use client";

import { useState } from "react";
import type { Language } from "../_lib/flow";
import { translate, type I18nKey } from "../_lib/i18n";
import {
  QUESTIONS,
  questionPromptI18nKey,
  type OracleFacts,
} from "../_lib/tree";
import { DISPLAY_ORDER, formatFactDisplay } from "./ConfirmationCard";

const COPY = {
  en: {
    choose: "Choose answers to share with my advisor",
    help: "Select each detail you want to share. Copy the preview, then paste it into WhatsApp and review it before you send. You can clear copied text on your device.",
    preview: "Your selected answers",
    copy: "Copy selected answers",
    copied: "Copied. Paste the summary into your chat with Bali Zero.",
    manual:
      "Select and copy the text in the preview to paste it into your chat.",
  },
  id: {
    choose: "Pilih jawaban untuk dibagikan kepada konsultan saya",
    help: "Pilih setiap rincian yang ingin Anda bagikan. Salin pratinjau, tempelkan ke WhatsApp, lalu periksa sebelum mengirim. Anda dapat menghapus teks yang telah disalin dari papan klip perangkat.",
    preview: "Jawaban yang Anda pilih",
    copy: "Salin jawaban yang dipilih",
    copied:
      "Tersalin. Tempelkan ringkasan ke percakapan Anda dengan Bali Zero.",
    manual:
      "Pilih dan salin teks pada pratinjau, lalu tempelkan ke percakapan Anda.",
  },
};

export function AdvisorAnswerSummary({
  facts,
  language,
}: {
  facts: OracleFacts;
  language: Language;
}) {
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [notice, setNotice] = useState<"copied" | "manual" | null>(null);
  const copy = COPY[language];
  const rows = DISPLAY_ORDER.flatMap((id) => {
    const value = facts[id];
    if (!value || value === "unsure") return [];
    const q = QUESTIONS[id];
    const label = translate(
      language,
      questionPromptI18nKey(q, facts) as I18nKey,
    );
    const values =
      q.kind === "review-gate" || q.kind === "country-codes"
        ? value.split(",")
        : [value];
    return values.map((part) => ({
      key: JSON.stringify([id, part]),
      label,
      value: formatFactDisplay(language, id, part),
    }));
  });
  if (!rows.length) return null;
  const preview = rows
    .filter((r) => selected.has(r.key))
    .map((r) => `${r.label} — ${r.value}`)
    .join("\n");
  async function copySelected() {
    try {
      await navigator.clipboard.writeText(preview);
      setNotice("copied");
    } catch {
      setNotice("manual");
    }
  }
  return (
    <details className="oracle-handoff-answers">
      <summary>{copy.choose}</summary>
      <p>{copy.help}</p>
      {rows.map((r) => (
        <label className="oracle-checklist__item" key={r.key}>
          <input
            type="checkbox"
            checked={selected.has(r.key)}
            onChange={(e) => {
              const checked = e.currentTarget.checked;
              setSelected((before) => {
                const next = new Set(before);
                if (checked) next.add(r.key);
                else next.delete(r.key);
                return next;
              });
              setNotice(null);
            }}
          />
          <span>
            {r.label} — {r.value}
          </span>
        </label>
      ))}
      {preview && (
        <>
          <label>
            {copy.preview}
            <textarea
              readOnly
              value={preview}
              rows={4}
              style={{ display: "block", width: "100%" }}
            />
          </label>
          <button type="button" onClick={copySelected}>
            {copy.copy}
          </button>
        </>
      )}
      {notice && <p role="status">{copy[notice]}</p>}
    </details>
  );
}
