"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ArrowLeft, ArrowRight, X } from "lucide-react";
import type { Language } from "../_lib/flow";
import {
  baliCalendarDate,
  questionPromptI18nKey,
  REVIEW_GATE_ITEMS,
  type OracleFacts,
  type OracleQuestion,
} from "../_lib/tree";
import { translate, type I18nKey } from "../_lib/i18n";
import {
  canonicalCountryCodes,
  getCountryOptions,
  isIsoAlpha2Code,
} from "../_lib/countries";
import { WhyWeAsk } from "./WhyWeAsk";
import { NotSure } from "./NotSure";
import { AtlasGlyph } from "./OracleScenery";
import { parseWholeNumberInput } from "../_lib/whole-number-input";

export interface QuestionScreenProps {
  language: Language;
  question: OracleQuestion;
  onAnswer: (value: string) => void;
  onSkip: () => void;
  onBack: () => void;
  canGoBack: boolean;
  eyebrow?: string;
  suggestion?: string;
  /** Atlas presentation for this question (BUILD-SPEC §5). "default" keeps
   * every existing option's DOM identical to before this build — only the
   * three named presentations swap the options markup. */
  presentation?: "default" | "world" | "permit" | "watershed";
  /** Watershed-only: reports the hovered/focused category so the caller can
   * preview its landscape before an answer commits. Never called for any
   * other presentation. */
  onPreviewOption?: (key: string | null) => void;
  /** Lane-aware reassurance banner (e.g. expired/urgent onshore copy). */
  noticeI18nKey?: I18nKey;
  /** Optional context note that is never interpreted as an eligibility gate. */
  courtesyNoteI18nKey?: I18nKey;
  /** Set when the flow reducer refused the last answer to THIS question
   * because it contradicts an already-known fact (`FlowState.blockedAnswer`
   * — see flow.ts). Rendered as an assertive, visually distinct banner:
   * this is a block, not a courtesy note. */
  conflictI18nKey?: I18nKey;
  /** Finding #5 (adversarial review 2026-07-17): the fact already recorded
   * for THIS question, if any — restores prior selections on re-visit
   * (Back/Edit). Only consumed by the review-gate checklist today (the
   * only `kind` whose local UI state doesn't already derive straight from
   * a single `onAnswer(key)` click). */
  currentAnswer?: string;
  /** The interview's answers so far. Read for one purpose only: choosing
   * between a question's standpoint-dependent prompts
   * (`questionPromptI18nKey`). Never consulted to select, gate or skip a
   * question — that is the reducer's job. */
  facts?: OracleFacts;
  /** Values for `{{name}}` placeholders in the prompt and its hint — today
   * only the retirement-age notice's date. */
  promptVars?: Record<string, string | number>;
  /** Navigation buttons shown under the options. Never an answer: choosing
   * one records nothing (the retirement-age notice's two exits). */
  secondaryActions?: readonly {
    key: string;
    labelI18nKey: I18nKey;
    onSelect: () => void;
  }[];
  /** Accessible name of the secondary-actions group. */
  secondaryActionsLabelI18nKey?: I18nKey;
}

/**
 * One question per screen — the GOV.UK skeleton (design doc §3). Mandatory
 * Back link, heading receives focus on mount for screen readers, a
 * one-sentence hint, options as large tappable cards (min 44px targets).
 */
export function QuestionScreen(props: QuestionScreenProps) {
  // Relocalization preserves a live edit. A different saved number must
  // never inherit another field's value, selection or rejected transfer.
  const key =
    props.question.kind === "number"
      ? props.question.id + ":" + (props.currentAnswer ?? "")
      : props.question.id;
  return <QuestionEditor key={key} {...props} />;
}

function QuestionEditor({
  language,
  question,
  onAnswer,
  onSkip,
  onBack,
  canGoBack,
  eyebrow,
  suggestion,
  presentation = "default",
  onPreviewOption,
  noticeI18nKey,
  courtesyNoteI18nKey,
  conflictI18nKey,
  currentAnswer,
  facts,
  promptVars,
  secondaryActions,
  secondaryActionsLabelI18nKey,
}: QuestionScreenProps) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [dateValue, setDateValue] = useState("");
  // OracleShell keys each screen by question id. Show its saved number on
  // the first render so a later effect cannot overwrite the user's edit.
  const [numberValue, setNumberValue] = useState(
    question.kind === "number" && currentAnswer !== "unsure"
      ? (currentAnswer ?? "")
      : "",
  );
  const numberField = useRef<HTMLInputElement>(null);
  // A submit can run in the same event turn, before React commits the alert.
  const rejectedTransfer = useRef(false);
  type TransferKind = "insertFromPaste" | "insertFromDrop";
  const pendingReplacement = useRef<{
    kind: TransferKind;
    same: boolean;
  } | null>(null);
  const [codeValue, setCodeValue] = useState("");
  const [countryCodes, setCountryCodes] = useState<readonly string[]>([]);
  const [inputError, setInputError] = useState<I18nKey | null>(null);

  // Browsers join the lines of pasted or dropped text in single-line
  // controls. Block the transfer and any stale value until the next edit.
  const focusForReplacement = useCallback(() => {
    // Retyping 45 after a refused transfer must replace 21, not produce 2145.
    numberField.current?.focus();
    numberField.current?.select();
  }, []);
  const refuseTransfer = useCallback(() => {
    pendingReplacement.current = null;
    rejectedTransfer.current = true;
    setInputError("question.single_line");
    focusForReplacement();
  }, [focusForReplacement]);

  useLayoutEffect(() => {
    const field = numberField.current;
    if (!field) return;
    // React's before-input polyfill can turn an Enter keypress into "\r".
    // Inspect native edits instead. Some input methods cannot cancel them.
    let rejectNextInput = false;
    let insertingDrop = false;
    function multiline(edit: InputEvent) {
      return (
        /[\r\n]/.test(edit.data ?? "") ||
        /[\r\n]/.test(edit.dataTransfer?.getData("text/plain") ?? "")
      );
    }
    const before = (edit: InputEvent) => {
      rejectNextInput = false;
      if (
        edit.inputType === "insertLineBreak" ||
        edit.inputType === "insertParagraph"
      )
        return;
      // A drop can insert at the pointer even over the full selection made
      // after a refusal. Only intercept a matching, explicit replacement.
      if (
        rejectedTransfer.current &&
        pendingReplacement.current?.kind === "insertFromDrop" &&
        edit.inputType === "insertFromDrop"
      ) {
        const plain = edit.dataTransfer?.getData("text/plain");
        const digits = edit.data ?? plain;
        if (
          edit.cancelable &&
          !edit.defaultPrevented &&
          !edit.isComposing &&
          digits &&
          /^\d+$/.test(digits) &&
          (!plain || plain === digits)
        ) {
          edit.preventDefault();
          pendingReplacement.current = null;
          // Keep this edit in the browser's undo history. setRangeText()
          // detaches the existing typing history and can re-append the old
          // digits on Redo. If insertion isn't supported, keep the refusal.
          const doc = field.ownerDocument;
          field.select();
          let applied = false;
          if (
            doc.activeElement === field &&
            field.selectionStart === 0 &&
            field.selectionEnd === field.value.length
          ) {
            insertingDrop = true;
            try {
              applied = doc.execCommand("insertText", false, digits);
            } catch {
              // Unsupported or nested editing commands must not submit.
            } finally {
              insertingDrop = false;
            }
          }
          if (applied && field.value === digits) {
            // The nested input did not reach React. Use the public setter
            // even for the same value so Undo to the old digits is an edit.
            field.value = digits;
            setNumberValue(digits);
            rejectedTransfer.current = false;
            setInputError(null);
            return;
          }
          if (field.value !== numberValue) field.value = numberValue;
          refuseTransfer();
          return;
        }
      } else if (!multiline(edit)) return;
      if (edit.cancelable) edit.preventDefault();
      else rejectNextInput = true;
      refuseTransfer();
    };
    const completed = (event: Event) => {
      // Commit only after the synchronous insertion succeeds in full.
      if (insertingDrop) {
        event.stopPropagation();
        return;
      }
      const edit = event as InputEvent;
      const replacement = pendingReplacement.current;
      pendingReplacement.current = null;
      // Without a usable beforeinput, never accept a browser-joined value.
      const joinedDrop =
        replacement?.kind === "insertFromDrop" &&
        field.value !== numberValue &&
        (edit.inputType !== replacement.kind || field.value !== edit.data);
      if (rejectNextInput || multiline(edit) || joinedDrop) {
        rejectNextInput = false;
        // The browser may already have joined the lines. Restore the last
        // controlled value before React can commit a change or submit it.
        event.stopPropagation();
        field.value = numberValue;
        refuseTransfer();
        return;
      }
      // A paste notification alone is not an edit. React may omit onChange
      // for an identical replacement, including an insertion with null data.
      if (
        rejectedTransfer.current &&
        edit.inputType?.startsWith("insert") &&
        edit.inputType !== "insertLineBreak" &&
        edit.inputType !== "insertParagraph" &&
        !edit.isComposing &&
        field.value === numberValue
      ) {
        const complete =
          edit.data === null
            ? replacement?.kind === edit.inputType && replacement.same
            : !!edit.data && edit.data === field.value;
        if (!complete) {
          focusForReplacement();
          return;
        }
        rejectedTransfer.current = false;
        setInputError(null);
      }
    };
    field.addEventListener("beforeinput", before);
    field.addEventListener("input", completed);
    return () => {
      field.removeEventListener("beforeinput", before);
      field.removeEventListener("input", completed);
    };
  }, [numberValue, refuseTransfer, focusForReplacement]);

  function rejectMultiline(text: string, kind: TransferKind) {
    // Remember full-field intent before the browser moves the drop caret.
    // Null input.data still requires the exact same digits. Keep no text.
    const field = numberField.current;
    pendingReplacement.current = null;
    if (
      rejectedTransfer.current &&
      field &&
      /^\d+$/.test(text) &&
      (text === field.value || kind === "insertFromDrop") &&
      field.selectionStart === 0 &&
      field.selectionEnd === field.value.length
    ) {
      const replacement = { kind, same: text === field.value };
      pendingReplacement.current = replacement;
      window.setTimeout(() => {
        if (pendingReplacement.current === replacement)
          pendingReplacement.current = null;
      }, 0);
    }
    if (!/[\r\n]/.test(text)) return false;
    refuseTransfer();
    return true;
  }

  const [flaggedItems, setFlaggedItems] = useState<Set<string>>(() =>
    parseReviewGateAnswer(currentAnswer),
  );

  useEffect(() => {
    if (numberField.current !== document.activeElement)
      headingRef.current?.focus();
  }, [question.id]);

  useEffect(() => {
    setDateValue(
      question.kind === "date" && currentAnswer !== "unsure"
        ? (currentAnswer ?? "")
        : "",
    );
    setCodeValue(
      question.kind === "status-code" && currentAnswer !== "unsure"
        ? (currentAnswer ?? "")
        : "",
    );
    setCountryCodes(
      question.kind === "country-codes" && currentAnswer !== "unsure"
        ? (currentAnswer ?? "")
            .split(",")
            .filter((code) => isIsoAlpha2Code(code))
        : [],
    );
    // Number screens mount with fresh state. Do not clear an early rejection.
    if (question.kind !== "number") setInputError(null);
    setFlaggedItems(parseReviewGateAnswer(currentAnswer));
  }, [currentAnswer, question.id, question.kind]);

  const promptKey = questionPromptI18nKey(question, facts ?? {}) as I18nKey;
  const hintKey = `${promptKey}.hint` as I18nKey;
  const hasHint = translate(language, hintKey) !== hintKey;
  const backButton = canGoBack && (
    <button type="button" className="oracle-question__back" onClick={onBack}>
      <ArrowLeft aria-hidden="true" size={16} />
      {translate(language, "back.button")}
    </button>
  );

  return (
    <div className="oracle-question" data-presentation={presentation}>
      {eyebrow ? (
        <div className="oracle-question__context">
          {backButton}
          <p className="oracle-atlas-eyebrow">{eyebrow}</p>
        </div>
      ) : (
        backButton
      )}

      {noticeI18nKey && (
        <p className="oracle-question__notice">
          {translate(language, noticeI18nKey)}
        </p>
      )}

      {conflictI18nKey && (
        <p
          className="oracle-question__notice oracle-question__notice--conflict"
          role="alert"
        >
          {translate(language, conflictI18nKey)}
        </p>
      )}

      <div>
        <h1 className="oracle-headline" tabIndex={-1} ref={headingRef}>
          {translate(language, promptKey, promptVars)}
        </h1>
        {suggestion && (
          <p className="oracle-question__hint" role="status">
            {language === "id"
              ? "Dari rencana Anda, periksa pilihan ini. "
              : "From your plans, check this answer. "}
            <strong>{suggestion}</strong>
          </p>
        )}
        {hasHint && (
          <p className="oracle-question__hint">
            {translate(language, hintKey, promptVars)}
          </p>
        )}
      </div>

      {question.whyWeAsk && (
        <WhyWeAsk
          language={language}
          i18nKey={question.whyWeAsk.i18nKey as I18nKey}
          decisionMapping={question.decisionMapping}
          // D11: the two stage presentations sit over the map/paper art, so
          // the full inline explanation (and its "Decision input:"/"Human
          // context only" boilerplate, now removed regardless — see
          // WhyWeAsk.tsx) is replaced by a collapsed trigger there; every
          // other question keeps the always-visible inline panel. ENDING-
          // ROUND scope extension: watershed's "Your direction only
          // chooses..." sentence (E10) is process explanation, not a
          // substantive hint — it now uses the SAME collapsed disclosure
          // as world/permit instead of always-visible inline text. No copy
          // removed, only its default visibility.
          variant={
            presentation === "world" ||
            presentation === "permit" ||
            presentation === "watershed"
              ? "disclosure"
              : "inline"
          }
        />
      )}

      {/* D11 (owner requirement, relayed by the coordinator): no
          internal/technical metadata on the public surface. This banner
          only ever repeated "this answer cannot select/rank/add/remove a
          visa path" — real, but implementation-internal — language; the
          fact-mapping behaviour it described is unchanged, only the prose
          is gone. */}

      {question.kind === "tiles" && (
        <div
          className="oracle-tiles"
          role="group"
          aria-label={translate(language, promptKey, promptVars)}
          onMouseLeave={
            presentation === "watershed"
              ? () => onPreviewOption?.(null)
              : undefined
          }
          onBlur={
            presentation === "watershed"
              ? (event) => {
                  // FIX-ROUND-2 S1: tile→tile focus keeps the preview alive
                  // (the browser fires blur/focus as one pair when Tab moves
                  // within the group) — only clear when focus is actually
                  // leaving the group (relatedTarget null, e.g. Tab to the
                  // address bar, or outside this element, e.g. to Back/Not
                  // sure).
                  const next = event.relatedTarget as Node | null;
                  if (!next || !event.currentTarget.contains(next)) {
                    onPreviewOption?.(null);
                  }
                }
              : undefined
          }
        >
          {question.options.map((option) =>
            presentation === "watershed" ? (
              <button
                key={option.key}
                type="button"
                className="oracle-tile oracle-atlas-branch"
                data-category={option.key}
                onPointerEnter={(event) => {
                  if (event.pointerType === "mouse")
                    onPreviewOption?.(option.key);
                }}
                onFocus={() => onPreviewOption?.(option.key)}
                onClick={() => onAnswer(option.key)}
              >
                <AtlasGlyph category={option.key} />
                <span>
                  {translate(language, option.labelI18nKey as I18nKey)}
                </span>
                <span className="oracle-atlas-branch__arrow" aria-hidden="true">
                  ↗
                </span>
              </button>
            ) : (
              <button
                key={option.key}
                type="button"
                className="oracle-tile"
                onClick={() => onAnswer(option.key)}
              >
                {translate(language, option.labelI18nKey as I18nKey)}
              </button>
            ),
          )}
        </div>
      )}

      {(question.kind === "branch" || question.kind === "choice") && (
        <div
          className={
            presentation === "world"
              ? "oracle-options oracle-atlas-choices"
              : presentation === "permit"
                ? "oracle-options oracle-atlas-permit-options"
                : "oracle-options"
          }
          role="group"
          aria-label={translate(language, promptKey, promptVars)}
        >
          {(presentation === "world"
            ? // FIX-ROUND-2 K4: the world presentation renders "no" (left
              // pin) before "yes" (right pin) so Tab order matches the
              // visual layout — labels/handlers unchanged, other
              // presentations keep the tree's own option order.
              [...question.options].sort((a, b) => {
                if (a.key === b.key) return 0;
                if (a.key === "no") return -1;
                if (b.key === "no") return 1;
                return 0;
              })
            : question.options
          ).map((option) => {
            const label = translate(language, option.labelI18nKey as I18nKey);
            if (presentation === "world") {
              return (
                <button
                  key={option.key}
                  type="button"
                  className="oracle-atlas-choice"
                  data-answer={option.key}
                  onClick={() => onAnswer(option.key)}
                >
                  <span className="oracle-atlas-pin" aria-hidden="true" />
                  <span className="oracle-atlas-pill">
                    {label}
                    <span aria-hidden="true"> →</span>
                  </span>
                </button>
              );
            }
            if (presentation === "permit") {
              return (
                <button
                  key={option.key}
                  type="button"
                  className="oracle-atlas-permit-answer"
                  data-answer={option.key}
                  onClick={() => onAnswer(option.key)}
                >
                  {label}
                </button>
              );
            }
            return (
              <button
                key={option.key}
                type="button"
                className="oracle-option-card"
                onClick={() => onAnswer(option.key)}
              >
                <span>{label}</span>
                <ArrowRight aria-hidden="true" size={18} />
              </button>
            );
          })}
        </div>
      )}

      {secondaryActions && secondaryActions.length > 0 && (
        <div
          className="oracle-options oracle-options--secondary"
          role="group"
          aria-label={
            secondaryActionsLabelI18nKey
              ? translate(language, secondaryActionsLabelI18nKey)
              : undefined
          }
        >
          {secondaryActions.map((action) => (
            <button
              key={action.key}
              type="button"
              className="oracle-option-card oracle-option-card--secondary"
              data-secondary-action={action.key}
              onClick={action.onSelect}
            >
              <span>{translate(language, action.labelI18nKey)}</span>
              <ArrowRight aria-hidden="true" size={18} />
            </button>
          ))}
        </div>
      )}

      {courtesyNoteI18nKey && (
        <p className="oracle-question__notice">
          {translate(language, courtesyNoteI18nKey)}
        </p>
      )}

      {question.kind === "date" && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (dateValue) onAnswer(dateValue);
          }}
          style={{
            display: "flex",
            flexDirection: "column",
            gap: "var(--space-4)",
          }}
        >
          <label
            style={{
              display: "flex",
              flexDirection: "column",
              gap: "var(--space-2)",
            }}
          >
            <span className="oracle-eyebrow">
              {translate(
                language,
                (question.dateInput?.labelI18nKey ??
                  "q.permit_expiry.label") as I18nKey,
              )}
            </span>
            <input
              type="date"
              required
              max={
                question.dateInput?.maxToday
                  ? baliCalendarDate(new Date())?.toISOString().slice(0, 10)
                  : undefined
              }
              value={dateValue}
              onChange={(e) => setDateValue(e.target.value)}
              style={{
                minHeight: 44,
                padding: "0.5rem 0.75rem",
                borderRadius: "var(--radius-md)",
                border: "1px solid var(--oracle-border-strong)",
                background: "var(--oracle-bg-elevated)",
                color: "var(--oracle-ink)",
                fontSize: "var(--text-base)",
                width: "fit-content",
              }}
            />
          </label>
          <button
            type="submit"
            className="oracle-option-card"
            style={{ width: "fit-content" }}
          >
            {translate(language, "confirmation.cta")}
            <ArrowRight aria-hidden="true" size={18} />
          </button>
        </form>
      )}

      {question.kind === "country-codes" && question.codeInput && (
        <CountryPicker
          language={language}
          questionId={question.id}
          labelI18nKey={question.codeInput.labelI18nKey as I18nKey}
          multiple={question.codeInput.multiple}
          maxSelections={question.codeInput.maxSelections ?? 1}
          selectedCodes={countryCodes}
          onChange={setCountryCodes}
          onSubmit={(codes) => onAnswer(codes)}
          onNotListed={onSkip}
        />
      )}

      {question.kind === "status-code" && question.codeInput && (
        <form
          className="oracle-input-form"
          onSubmit={(event) => {
            event.preventDefault();
            const normalized = normalizeStatusCode(
              codeValue,
              question.codeInput!.maxLength ?? 32,
            );
            if (normalized === null) {
              setInputError("question.invalid_status_code");
              return;
            }
            setInputError(null);
            onAnswer(normalized);
          }}
        >
          <label className="oracle-input-label">
            <span className="oracle-eyebrow">
              {translate(language, question.codeInput.labelI18nKey as I18nKey)}
            </span>
            <input
              type="text"
              required
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck={false}
              maxLength={question.codeInput.maxLength ?? 32}
              value={codeValue}
              onChange={(event) => {
                setCodeValue(event.target.value.toUpperCase());
                setInputError(null);
              }}
              placeholder={"E31"}
              aria-describedby={inputError ? `${question.id}-error` : undefined}
              aria-invalid={inputError !== null}
              className="oracle-form-control"
            />
          </label>
          {inputError && (
            <p
              id={`${question.id}-error`}
              className="oracle-input-error"
              role="alert"
            >
              {translate(language, inputError)}
            </p>
          )}
          <button type="submit" className="oracle-option-card oracle-submit">
            {translate(language, "question.continue")}
            <ArrowRight aria-hidden="true" size={18} />
          </button>
        </form>
      )}

      {question.kind === "number" && question.numberInput && (
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            const { min, max } = question.numberInput!;
            const raw = numberField.current?.value ?? "";
            const value = parseWholeNumberInput(raw, min, max);
            if (rejectedTransfer.current) {
              focusForReplacement();
              return;
            }
            if (value === null) {
              setInputError(
                /^\d+$/.test(raw)
                  ? "question.number_range"
                  : "question.whole_digits",
              );
              numberField.current?.focus();
              return;
            }
            onAnswer(String(value));
          }}
          className="oracle-input-form"
        >
          <label className="oracle-input-label">
            <span className="oracle-eyebrow">
              {translate(
                language,
                question.numberInput.labelI18nKey as I18nKey,
              )}
            </span>
            <span className="oracle-number-input">
              <input
                ref={numberField}
                type="text"
                inputMode="numeric"
                required
                autoComplete="off"
                spellCheck={false}
                autoCorrect="off"
                value={numberValue}
                onChange={(event) => {
                  pendingReplacement.current = null;
                  rejectedTransfer.current = false;
                  setNumberValue(event.target.value);
                  setInputError(null);
                }}
                onPaste={(event) => {
                  if (
                    rejectMultiline(
                      event.clipboardData.getData("text/plain"),
                      "insertFromPaste",
                    )
                  )
                    event.preventDefault();
                }}
                onDrop={(event) => {
                  if (
                    rejectMultiline(
                      event.dataTransfer.getData("text/plain"),
                      "insertFromDrop",
                    )
                  )
                    event.preventDefault();
                }}
                aria-invalid={inputError !== null}
                aria-describedby={
                  inputError ? `${question.id}-error` : undefined
                }
                className="oracle-form-control ph-no-capture"
                data-sentry-block=""
                data-hj-suppress=""
              />
              <span>
                {translate(
                  language,
                  question.numberInput.unitI18nKey as I18nKey,
                )}
              </span>
            </span>
          </label>
          {inputError && (
            <p
              id={`${question.id}-error`}
              className="oracle-input-error"
              role="alert"
            >
              {translate(language, inputError, {
                min: question.numberInput.min,
                max: question.numberInput.max,
              })}
            </p>
          )}
          <button type="submit" className="oracle-option-card oracle-submit">
            {translate(language, "question.continue")}
            <ArrowRight aria-hidden="true" size={18} />
          </button>
        </form>
      )}

      {question.kind === "review-gate" && (
        <ReviewGateChecklist
          language={language}
          flagged={flaggedItems}
          onToggle={(item) =>
            setFlaggedItems((prev) => toggleReviewGateItem(prev, item))
          }
          onContinue={() => onAnswer(serializeReviewGateAnswer(flaggedItems))}
        />
      )}

      {question.notSure && <NotSure language={language} onSkip={onSkip} />}
    </div>
  );
}

function CountryPicker({
  language,
  questionId,
  labelI18nKey,
  multiple,
  maxSelections,
  selectedCodes,
  onChange,
  onSubmit,
  onNotListed,
}: {
  language: Language;
  questionId: string;
  labelI18nKey: I18nKey;
  multiple: boolean;
  maxSelections: number;
  selectedCodes: readonly string[];
  onChange: (codes: readonly string[]) => void;
  onSubmit: (codes: string) => void;
  onNotListed: () => void;
}) {
  const [pendingCode, setPendingCode] = useState("");
  const [countryQuery, setCountryQuery] = useState("");
  const options = useMemo(() => getCountryOptions(language), [language]);
  const nameByCode = useMemo(
    () =>
      new Map<string, string>(options.map(({ code, name }) => [code, name])),
    [options],
  );
  // Predictive filter (D-V5): 190+ countries in a plain <select> forces
  // scroll-and-scan. This narrows the <option> list client-side by name or
  // code — no new dependency, no change to how a selection is committed.
  const filteredOptions = useMemo(() => {
    const query = countryQuery.trim().toLowerCase();
    if (!query) return options;
    return options.filter(
      ({ code, name }) =>
        name.toLowerCase().includes(query) ||
        code.toLowerCase().includes(query),
    );
  }, [options, countryQuery]);
  const selectId = `${questionId}-country`;
  const searchId = `${questionId}-country-search`;
  const maxReached = selectedCodes.length >= maxSelections;

  useEffect(() => {
    setPendingCode("");
    setCountryQuery("");
  }, [language, questionId]);

  const addPendingCountry = () => {
    if (!isIsoAlpha2Code(pendingCode)) return;
    if (selectedCodes.length >= maxSelections) return;
    onChange(
      multiple
        ? Array.from(new Set([...selectedCodes, pendingCode])).sort()
        : [pendingCode],
    );
    setPendingCode("");
  };

  const canonical = canonicalCountryCodes(selectedCodes, multiple);

  return (
    <form
      className="oracle-input-form oracle-country-picker"
      onSubmit={(event) => {
        event.preventDefault();
        if (canonical) onSubmit(canonical);
      }}
    >
      <label className="oracle-input-label" htmlFor={selectId}>
        <span className="oracle-eyebrow">
          {translate(language, labelI18nKey)}
        </span>
      </label>
      <label className="oracle-input-label" htmlFor={searchId}>
        <span className="oracle-sr-only">
          {translate(language, "question.country_picker.search")}
        </span>
        <input
          id={searchId}
          type="text"
          className="oracle-form-control"
          value={countryQuery}
          onChange={(event) => setCountryQuery(event.target.value)}
          placeholder={translate(
            language,
            "question.country_picker.search_placeholder",
          )}
          autoComplete="off"
        />
      </label>
      <div className="oracle-country-picker__control">
        <select
          id={selectId}
          className="oracle-form-control"
          value={pendingCode}
          onChange={(event) => {
            const value = event.target.value;
            if (value === "not-listed") {
              onChange([]);
              onNotListed();
              return;
            }
            setPendingCode(value);
            if (!multiple && isIsoAlpha2Code(value)) {
              onChange([value]);
            }
          }}
        >
          <option value="">
            {translate(language, "question.country_picker.placeholder")}
          </option>
          {filteredOptions.map(({ code, name }) => (
            <option
              key={code}
              value={code}
              disabled={selectedCodes.includes(code)}
            >
              {name} ({code})
            </option>
          ))}
          <option value="not-listed">
            {translate(language, "question.country_picker.not_listed")}
          </option>
        </select>
        {multiple && (
          <button
            type="button"
            className="oracle-country-picker__add"
            onClick={addPendingCountry}
            disabled={!isIsoAlpha2Code(pendingCode) || maxReached}
          >
            {translate(language, "question.country_picker.add")}
          </button>
        )}
      </div>

      {multiple && maxReached && (
        <p className="oracle-input-error" role="status" aria-live="polite">
          {translate(language, "question.country_picker.max", {
            count: maxSelections,
          })}
        </p>
      )}

      {selectedCodes.length > 0 && (
        <ul
          className="oracle-country-picker__chips"
          aria-label={translate(language, "question.country_picker.selected")}
          aria-live="polite"
        >
          {selectedCodes.map((code) => {
            const name = nameByCode.get(code) ?? code;
            return (
              <li key={code} className="oracle-country-picker__chip">
                <span>
                  {name} ({code})
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onChange(selectedCodes.filter((item) => item !== code))
                  }
                  aria-label={translate(
                    language,
                    "question.country_picker.remove",
                    { country: name },
                  )}
                >
                  <X aria-hidden="true" size={15} />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      <button
        type="submit"
        className="oracle-option-card oracle-submit"
        disabled={canonical === null}
      >
        {translate(language, "question.continue")}
        <ArrowRight aria-hidden="true" size={18} />
      </button>
    </form>
  );
}

function normalizeStatusCode(value: string, maxLength: number): string | null {
  const normalized = value.trim().toUpperCase();
  return normalized.length <= maxLength && /^[A-Z][A-Z0-9-]*$/.test(normalized)
    ? normalized
    : null;
}

/** Finding #5 (adversarial review 2026-07-17): parse the persisted CSV
 * review-gate answer back into a selection set — the inverse of
 * `serializeReviewGateAnswer` below, used to restore prior selections when
 * the question is re-visited via Back/Edit. */
function parseReviewGateAnswer(value: string | undefined): Set<string> {
  if (!value) return new Set();
  return new Set(value.split(",").filter(Boolean));
}

/** The persisted fact value: "none" alone, or the sorted comma-joined set
 * of flagged item keys — never both (mutual exclusivity is enforced by
 * `toggleReviewGateItem`, not here). Still option keys, never free text. */
function serializeReviewGateAnswer(items: Set<string>): string {
  return Array.from(items).sort().join(",");
}

/** "None of these apply to me" is mutually exclusive with every real flag:
 * picking it clears everything else, and picking any real flag drops
 * "none" if it was set. Toggling an already-selected item deselects it
 * (so the checklist can always return to its unanswered, Continue-disabled
 * state rather than silently falling back to a default). */
function toggleReviewGateItem(prev: Set<string>, item: string): Set<string> {
  if (item === "none") {
    return prev.has("none") ? new Set() : new Set(["none"]);
  }
  const next = new Set(prev);
  next.delete("none");
  if (next.has(item)) next.delete(item);
  else next.add(item);
  return next;
}

function ReviewGateChecklist({
  language,
  flagged,
  onToggle,
  onContinue,
}: {
  language: Language;
  flagged: Set<string>;
  onToggle: (item: string) => void;
  onContinue: () => void;
}) {
  // Finding #5: Continue stays disabled until an explicit choice is made —
  // no more silent "press Continue with nothing checked = none" default.
  const hasSelection = flagged.size > 0;
  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: "var(--space-4)",
      }}
    >
      <fieldset
        className="oracle-checklist"
        style={{ border: "none", padding: 0, margin: 0 }}
      >
        <legend className="oracle-sr-only">
          {translate(language, "q.review_gate" as I18nKey)}
        </legend>
        {REVIEW_GATE_ITEMS.map((item) => (
          <label key={item} className="oracle-checklist__item">
            <input
              type="checkbox"
              checked={flagged.has(item)}
              onChange={() => onToggle(item)}
            />
            {translate(language, `q.review_gate.item.${item}` as I18nKey)}
          </label>
        ))}
      </fieldset>
      <button
        type="button"
        className="oracle-option-card"
        style={{ width: "fit-content" }}
        onClick={onContinue}
        disabled={!hasSelection}
        aria-disabled={!hasSelection}
      >
        {translate(language, "confirmation.cta")}
        <ArrowRight aria-hidden="true" size={18} />
      </button>
    </div>
  );
}
