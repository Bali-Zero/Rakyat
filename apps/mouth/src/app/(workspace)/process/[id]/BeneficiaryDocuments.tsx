"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Client, ClientDocument, Practice } from "@/lib/api/crm/crm.types";
import { ClientPicker } from "../../second-home/components/ClientPicker";
import styles from "./PracticeCockpitCards.module.css";

export function BeneficiaryDocuments({
  practice,
  refresh,
}: {
  practice: Practice;
  refresh: () => Promise<void>;
}) {
  const [person, setPerson] = useState<Client | null>(null);
  const [docs, setDocs] = useState<ClientDocument[]>([]);
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    let active = true;
    setDocs([]);
    setSelected("");
    setError("");
    if (person) {
      api.crm
        .getClientDocuments(person.id, "immigration")
        .then((items) => {
          if (active)
            setDocs(
              items.filter(
                (d) =>
                  d.client_id === person.id &&
                  !d.deleted_at &&
                  !d.is_archived &&
                  !d.family_member_id &&
                  d.status !== "rejected",
              ),
            );
        })
        .catch(() => {
          if (active) setError("Could not load the beneficiary’s documents.");
        });
    }
    return () => {
      active = false;
    };
  }, [person]);

  async function link() {
    if (
      !person ||
      !docs.some(
        (d) => d.client_id === person.id && String(d.id) === selected,
      ) ||
      busy
    )
      return;
    setBusy(true);
    setError("");
    try {
      await api.post(
        `/api/crm/practices/${practice.id}/beneficiary-documents`,
        { client_id: person.id, document_id: Number(selected) },
      );
      await refresh();
      setEditing(false);
      setPerson(null);
    } catch {
      setError(
        "Could not verify the link. Reload the process and check its documents.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(documentId: number) {
    if (
      busy ||
      !window.confirm(
        "Permanently remove this link? This document cannot be linked to this process again. The original stays in the beneficiary’s dossier.",
      )
    )
      return;
    setBusy(true);
    setError("");
    try {
      await api.post(
        `/api/crm/practices/${practice.id}/beneficiary-documents/${documentId}/withdraw`,
        {},
      );
      await refresh();
    } catch {
      setError(
        "Could not verify the removal. Reload the process to check its documents.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={styles.sideCard}>
      <h3>Beneficiary documents</h3>
      {practice.beneficiary_documents?.map((d) => (
        <p key={d.document_id}>
          <Link href={`/clients/${d.client_id}`}>{d.client_name}</Link>
          {" · "}
          <a
            href={`https://drive.google.com/open?id=${encodeURIComponent(d.file_id)}`}
            target="_blank"
            rel="noopener noreferrer"
          >
            {d.document_name}
          </a>{" "}
          <button
            type="button"
            className={styles.textButton}
            disabled={busy}
            onClick={() => void withdraw(d.document_id)}
          >
            Remove link
          </button>
        </p>
      ))}
      {practice.confirmed_company_payments?.map((p) => (
        <p key={p.confirmation_id}>
          {p.payer_name} paid{" "}
          {new Intl.NumberFormat("en-ID", {
            style: "currency",
            currency: "IDR",
            maximumFractionDigits: 0,
          }).format(p.amount_idr)}{" "}
          toward invoice {p.invoice_number} on {p.txn_date}.
        </p>
      ))}
      {!editing ? (
        <button
          type="button"
          className={styles.textButton}
          onClick={() => setEditing(true)}
        >
          Link a beneficiary’s permit
        </button>
      ) : (
        <fieldset disabled={busy} className={styles.editor}>
          <legend>Choose the permit holder and their document</legend>
          <ClientPicker
            selectedClient={person}
            onSelect={setPerson}
            onClear={() => setPerson(null)}
          />
          {person && (
            <label>
              Immigration document{" "}
              <select
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
              >
                <option value="">Select a document</option>
                {docs
                  .filter((d) => d.client_id === person.id)
                  .map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.file_name || d.document_type}
                    </option>
                  ))}
              </select>
            </label>
          )}
          <button
            type="button"
            disabled={!selected || busy}
            onClick={() => void link()}
          >
            Confirm beneficiary and link
          </button>
          <button
            type="button"
            onClick={() => {
              setEditing(false);
              setPerson(null);
            }}
          >
            Cancel
          </button>
        </fieldset>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
