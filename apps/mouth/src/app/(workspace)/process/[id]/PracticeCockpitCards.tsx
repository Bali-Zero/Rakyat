"use client";

import Link from "next/link";
import { Loader2 } from "lucide-react";
import { Money } from "@balizero/core";
import {
  type KeyboardEvent,
  type RefObject,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import type { PracticeStatusChange } from "@/lib/api/crm/crm.types";
import { expiryNote, historyLine, paymentPill } from "./practice-history";
import styles from "./PracticeCockpitCards.module.css";

type SavePriceField = "quoted_price" | "actual_price";
type EditingPrice = "quoted" | "actual" | null;

export interface PracticeClientCardProps {
  clientId: number;
  name?: string | null;
  phone?: string | null;
  email?: string | null;
  nationality?: string | null;
  lead?: string | null;
}

export function PracticeClientCard({
  clientId,
  name,
  phone,
  email,
  nationality,
  lead,
}: PracticeClientCardProps) {
  const noContactDetails = !name && !phone && !email;
  const phoneDigits = phone?.replace(/\D/g, "");

  return (
    <section className={styles.sideCard} data-testid="practice-client-card">
      <h3>Client</h3>
      <dl className={styles.rows}>
        <dt>Name</dt>
        <dd>
          <Link href={`/clients/${clientId}`}>
            {name || `Client #${clientId}`}
          </Link>
        </dd>
        {phone && phoneDigits ? (
          <>
            <dt>WhatsApp</dt>
            <dd>
              <a
                href={`https://wa.me/${phoneDigits}`}
                rel="noopener noreferrer"
                target="_blank"
              >
                {phone}
              </a>
            </dd>
          </>
        ) : null}
        {email ? (
          <>
            <dt>Email</dt>
            <dd>
              <a href={`mailto:${email}`}>{email}</a>
            </dd>
          </>
        ) : null}
        {nationality ? (
          <>
            <dt>Nationality</dt>
            <dd>{nationality}</dd>
          </>
        ) : null}
        {lead ? (
          <>
            <dt>Lead</dt>
            <dd>{lead}</dd>
          </>
        ) : null}
      </dl>
      {noContactDetails ? (
        <p className={styles.muted}>
          Contact details are shown to the practice&apos;s creator and the
          client&apos;s lead.
        </p>
      ) : null}
    </section>
  );
}

export interface PracticeMoneyCardProps {
  status: string | null | undefined;
  paymentStatus: string | null | undefined;
  history?: PracticeStatusChange[];
  invoiceCompanyName?: string | null;
  quotedPrice?: number | null;
  actualPrice?: number | null;
  canEdit: boolean;
  invoicePickerOpen: boolean;
  invoicePickerId: string;
  editingPrice: EditingPrice;
  priceValue: string;
  isSavingPrice: boolean;
  onToggleInvoicePicker?: () => void;
  onStartPriceEdit?: (price: Exclude<EditingPrice, null>) => void;
  onPriceChange?: (value: string) => void;
  onSavePrice?: (field: SavePriceField) => void;
  onCancelPriceEdit?: () => void;
}

export function PracticeMoneyCard({
  status,
  paymentStatus,
  history,
  invoiceCompanyName,
  quotedPrice,
  actualPrice,
  canEdit,
  invoicePickerOpen,
  invoicePickerId,
  editingPrice,
  priceValue,
  isSavingPrice,
  onToggleInvoicePicker,
  onStartPriceEdit,
  onPriceChange,
  onSavePrice,
  onCancelPriceEdit,
}: PracticeMoneyCardProps) {
  const quotedButton = useRef<HTMLButtonElement>(null);
  const actualButton = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const changeButton = useRef<HTMLButtonElement>(null);
  const previousEditing = useRef<EditingPrice>(editingPrice);
  const previousPickerOpen = useRef(invoicePickerOpen);
  const pill = paymentPill(status, paymentStatus, history);
  const canEditPrices = Boolean(
    canEdit &&
    onStartPriceEdit &&
    onPriceChange &&
    onSavePrice &&
    onCancelPriceEdit,
  );

  useEffect(() => {
    if (editingPrice && input.current) input.current.focus();
  }, [editingPrice]);

  useEffect(() => {
    const ended = previousEditing.current && !editingPrice;
    if (ended && document.activeElement === document.body) {
      (previousEditing.current === "quoted"
        ? quotedButton
        : actualButton
      ).current?.focus();
    }
    previousEditing.current = editingPrice;
  }, [editingPrice]);

  useEffect(() => {
    if (
      previousPickerOpen.current &&
      !invoicePickerOpen &&
      document.activeElement === document.body
    ) {
      changeButton.current?.focus();
    }
    previousPickerOpen.current = invoicePickerOpen;
  }, [invoicePickerOpen]);

  const save = (field: SavePriceField) => {
    if (isSavingPrice) return;
    if (!priceValue.trim()) {
      onCancelPriceEdit?.();
      return;
    }
    onSavePrice?.(field);
  };

  const editor = (
    label: string,
    field: SavePriceField,
    onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => void,
  ) => (
    <div className={styles.editor}>
      <input
        ref={input}
        aria-label={label}
        min="0"
        onChange={(event) => onPriceChange?.(event.target.value)}
        onKeyDown={onKeyDown}
        step="1"
        type="number"
        value={priceValue}
      />
      {isSavingPrice ? (
        <Loader2 aria-label="Saving" className={styles.spinner} />
      ) : (
        <button
          className={styles.textButton}
          onClick={() => save(field)}
          type="button"
        >
          Save
        </button>
      )}
    </div>
  );

  const priceRow = (
    label: string,
    kind: Exclude<EditingPrice, null>,
    field: SavePriceField,
    value: number | null | undefined,
    button: RefObject<HTMLButtonElement | null>,
  ) => {
    const editing = editingPrice === kind;
    const suffix = kind === "quoted" ? "quoted price" : "final price";
    return (
      <>
        <dt>{label}</dt>
        <dd>
          {editing && canEditPrices ? (
            editor(label, field, (event) => {
              if (event.key === "Escape") onCancelPriceEdit?.();
              if (event.key === "Enter") {
                event.preventDefault();
                if (!event.repeat) save(field);
              }
            })
          ) : canEditPrices ? (
            <button
              ref={button}
              onClick={() => onStartPriceEdit?.(kind)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && event.repeat)
                  event.preventDefault();
              }}
              title="Click to edit"
              type="button"
            >
              {value != null ? <Money value={value} /> : "Not set"}
              <span className={styles.srOnly}>, edit {suffix}</span>
            </button>
          ) : value != null ? (
            <Money value={value} />
          ) : (
            "Not set"
          )}
        </dd>
      </>
    );
  };

  return (
    <section className={styles.sideCard} data-testid="practice-money-card">
      <h3>Money</h3>
      <dl className={styles.rows}>
        <dt>Invoice to</dt>
        <dd className={styles.invoiceTo}>
          <span>{invoiceCompanyName || "The client"}</span>
          {canEdit && onToggleInvoicePicker ? (
            <button
              ref={changeButton}
              aria-controls={invoicePickerId}
              aria-expanded={invoicePickerOpen}
              className={styles.textButton}
              onClick={onToggleInvoicePicker}
              type="button"
            >
              Change
            </button>
          ) : null}
        </dd>
        {priceRow(
          "Quoted price",
          "quoted",
          "quoted_price",
          quotedPrice,
          quotedButton,
        )}
        {priceRow(
          "Final price",
          "actual",
          "actual_price",
          actualPrice,
          actualButton,
        )}
        <dt>Payment</dt>
        <dd>
          <span className={`${styles.pill} ${styles[`pill${pill.tone}`]}`}>
            {pill.label}
          </span>
        </dd>
      </dl>
      <p className={styles.muted}>Payment status is updated by Accounting.</p>
    </section>
  );
}

export interface PracticeDetailsCardProps {
  priority?: string | null;
  createdAt?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
  expiryDate?: string | null;
  canEdit: boolean;
  isUpdatingPriority: boolean;
  onCyclePriority?: () => void;
  formatDate: (date: string) => string;
  formatLongSpan: (days: number) => string;
}

export function PracticeDetailsCard({
  priority,
  createdAt,
  startedAt,
  completedAt,
  expiryDate,
  canEdit,
  isUpdatingPriority,
  onCyclePriority,
  formatDate,
  formatLongSpan,
}: PracticeDetailsCardProps) {
  const priorityLabel = `${priority || "normal"}`.replace(/^./, (letter) =>
    letter.toUpperCase(),
  );
  const expiry = expiryDate
    ? expiryNote(expiryDate, Date.now(), formatLongSpan)
    : null;
  const priorityButton = useRef<HTMLButtonElement>(null);
  const wasUpdatingPriority = useRef(isUpdatingPriority);

  // The button is disabled while the write runs, and a disabled control cannot hold
  // the focus: when the write ends with the focus on nothing, the button takes it back.
  useEffect(() => {
    if (
      wasUpdatingPriority.current &&
      !isUpdatingPriority &&
      document.activeElement === document.body
    ) {
      priorityButton.current?.focus();
    }
    wasUpdatingPriority.current = isUpdatingPriority;
  }, [isUpdatingPriority]);

  return (
    <section className={styles.sideCard} data-testid="practice-details-card">
      <h3>Details</h3>
      <dl className={styles.rows}>
        <dt>Priority</dt>
        <dd>
          {canEdit && onCyclePriority ? (
            <button
              ref={priorityButton}
              disabled={isUpdatingPriority}
              onClick={onCyclePriority}
              type="button"
            >
              {priorityLabel}
              <span className={styles.srOnly}>, cycle priority</span>
            </button>
          ) : (
            priorityLabel
          )}
        </dd>
        {createdAt ? (
          <DateRow label="Created" value={formatDate(createdAt)} />
        ) : null}
        {startedAt ? (
          <DateRow label="Started" value={formatDate(startedAt)} />
        ) : null}
        {completedAt ? (
          <DateRow label="Completed" value={formatDate(completedAt)} />
        ) : null}
        {expiryDate ? (
          <>
            <dt>Expires</dt>
            <dd className={styles.expiry}>
              <span>{formatDate(expiryDate)}</span>
              {expiry ? <span>{expiry}</span> : null}
            </dd>
          </>
        ) : null}
      </dl>
    </section>
  );
}

function DateRow({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </>
  );
}

export interface PracticeStatusHistoryCardProps {
  entries?: PracticeStatusChange[];
}

export function PracticeStatusHistoryCard({
  entries,
}: PracticeStatusHistoryCardProps) {
  const [expanded, setExpanded] = useState(false);
  const visible = expanded ? entries : entries?.slice(0, 5);

  return (
    <section
      className={styles.sideCard}
      data-testid="practice-status-history-card"
    >
      <h3>Status history</h3>
      {entries?.length ? (
        <>
          <ol className={styles.history}>
            {visible?.map((entry, index) => {
              const line = historyLine(entry);
              return (
                <li key={`${entry.at}-${index}`}>
                  <time dateTime={line.iso ?? undefined}>{line.date}</time>
                  <span className={styles.historyText}>
                    {line.text}
                    {line.by ? (
                      <>
                        {" · "}
                        <span className={styles.historyBy}>{line.by}</span>
                      </>
                    ) : null}
                  </span>
                </li>
              );
            })}
          </ol>
          {entries.length > 5 ? (
            <button
              aria-expanded={expanded}
              className={styles.textButton}
              onClick={() => setExpanded((value) => !value)}
              type="button"
            >
              {expanded ? "Show fewer" : `Show all ${entries.length}`}
            </button>
          ) : null}
        </>
      ) : (
        <p className={styles.muted}>No change recorded yet.</p>
      )}
    </section>
  );
}

export interface PracticeNotesCardProps {
  notes?: string | null;
  canEdit: boolean;
  isEditing: boolean;
  value: string;
  isSaving: boolean;
  onStartEdit?: () => void;
  onChange?: (value: string) => void;
  onSave?: () => void;
  onCancel?: () => void;
}

export function PracticeNotesCard({
  notes,
  canEdit,
  isEditing,
  value,
  isSaving,
  onStartEdit,
  onChange,
  onSave,
  onCancel,
}: PracticeNotesCardProps) {
  const editButton = useRef<HTMLButtonElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const previousEditing = useRef(isEditing);
  const canEditNotes = Boolean(onChange && onSave && onCancel && onStartEdit);

  useEffect(() => {
    if (isEditing) textarea.current?.focus();
  }, [isEditing]);

  useEffect(() => {
    if (
      previousEditing.current &&
      !isEditing &&
      document.activeElement === document.body
    ) {
      editButton.current?.focus();
    }
    previousEditing.current = isEditing;
  }, [isEditing]);

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Escape" && !isSaving) {
      onCancel?.();
      return;
    }
    if (
      event.key === "Enter" &&
      (event.ctrlKey || event.metaKey) &&
      !isSaving
    ) {
      onSave?.();
    }
  };

  return (
    <section className={styles.notesCard} data-testid="practice-notes-card">
      <h2>Notes</h2>
      {isEditing && canEdit && canEditNotes ? (
        <div className={styles.notesEditor}>
          <textarea
            ref={textarea}
            aria-label="Notes"
            onChange={(event) => onChange?.(event.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Add internal notes about this process… (⌘↵ to save)"
            rows={5}
            value={value}
          />
          <div className={styles.noteActions}>
            <button
              className={styles.textButton}
              disabled={isSaving}
              onClick={onCancel}
              type="button"
            >
              Cancel
            </button>
            <button
              aria-label={isSaving ? "Save" : undefined}
              className={styles.textButton}
              disabled={isSaving}
              onClick={onSave}
              type="button"
            >
              {isSaving ? (
                <Loader2
                  aria-hidden="true"
                  className={styles.spinner}
                  data-testid="notes-saving-spinner"
                />
              ) : (
                "Save"
              )}
            </button>
          </div>
        </div>
      ) : (
        <>
          {notes ? (
            <p className={styles.noteText}>{notes}</p>
          ) : (
            <p className={styles.muted}>No notes yet.</p>
          )}
          {canEdit && canEditNotes ? (
            <button
              ref={editButton}
              className={styles.textButton}
              onClick={onStartEdit}
              type="button"
            >
              Edit notes
            </button>
          ) : null}
        </>
      )}
    </section>
  );
}
