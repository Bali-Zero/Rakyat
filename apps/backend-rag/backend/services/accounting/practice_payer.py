"""Read the company that paid a case invoice, independently of the permit holder."""

from backend.services.accounting.matcher import (
    company_name_tokens,
    confirmed_company,
    statement_sender,
)
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL


async def corporate_payments(conn, practice: dict, beneficiaries: set[int]) -> list[dict]:
    # A person who owns the process is already an established beneficiary. A
    # company-owned process needs an explicit, document-backed beneficiary.
    billed = practice.get("client_name") or ""
    corporate_owner = bool(company_name_tokens(billed)[0])
    if corporate_owner and not beneficiaries.difference({practice["client_id"]}):
        return []
    if not practice.get("id") or not billed or practice.get("family_member_id"):
        return []
    rows = await conn.fetch(
        f"""SELECT r.id,r.amount_applied_idr,bt.description,bt.txn_date,
                   i.invoice_number,c.full_name AS invoice_client,co.company_name,owner.client_type AS owner_type
            FROM reconciliation_log r
            JOIN bank_transactions bt ON bt.id=r.bank_txn_id
            JOIN bank_statements bs ON bs.id=bt.statement_id
            JOIN invoices i ON i.practice_id=r.practice_id
              AND r.invoice_ids = jsonb_build_array(i.id)
            JOIN clients c ON c.id=i.client_id
            JOIN practices p ON p.id=r.practice_id
            JOIN clients owner ON owner.id=p.client_id
            LEFT JOIN companies co ON co.id=p.invoice_company_id
            WHERE r.practice_id=$1 AND {STANDING_CONFIRMATION_SQL}
              AND bt.direction='credit' AND bt.amount_idr>0 AND r.amount_applied_idr>0
              AND r.amount_applied_idr<=bt.amount_idr
            ORDER BY bt.txn_date,r.id""",
        practice["id"],
    )
    result = []
    for row in rows:
        company_case = corporate_owner or row["owner_type"] == "company"
        if company_case and not beneficiaries.difference({practice["client_id"]}):
            continue
        sender = statement_sender(row["description"])
        if not sender:
            continue
        candidates = [row["invoice_client"], row["company_name"] or ""]
        # A legal-entity designator inside the bank sender field is also
        # independent evidence when the invoice is addressed to the individual.
        if not company_case and company_name_tokens(sender)[0]:
            candidates.append(sender)
        if confirmed_company(sender, candidates):
            result.append(
                {
                    "confirmation_id": row["id"],
                    "payer_name": sender,
                    "invoice_number": row["invoice_number"],
                    "amount_idr": int(row["amount_applied_idr"]),
                    "txn_date": row["txn_date"],
                }
            )
    return result
