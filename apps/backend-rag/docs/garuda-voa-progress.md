# Visa on Arrival status in My and Kita

A Garuda application has its own immigration decision and payment outcome. A CRM
practice also has an operational status that governs completion and staff bonuses.
A read of the My matters list, My matter detail or Kita CRM practice detail may
include the optional `voa_stage` field. Its values are received, in_review,
blocked, submitted, approved, delivered, rejected and refunded.

The read starts with cases the viewer can already see. One lookup connects the
CRM source key to the original paid event and checks the customer, service type
and current mailbox. The stage carries no order number, evidence or staff notes.
My excludes hidden cases. Staff who already have CRM access can check the stage before making a case visible. Unmatched cases receive no stage. A refunded order takes precedence
over an older immigration decision.

My and the Vault stop offering uploads for a closed application. My retains the existing document actions during a file request. The staff detail
shows a reconciliation reminder if the recorded CRM payment still says paid after
a refund. Reading a stage cannot post a payment, close a practice, send a message
or award a bonus.

My and Vault check the current client, visibility and active CRM status again
before storing a file. When a mailbox or service changes, the old order no
longer supplies a stage. The visible, active CRM practice can still receive its
own documents. A matching delivered, rejected or refunded application blocks
both upload paths even if the client has an older page open.

Manual cases that use the same catalogue codes skip the order lookup. An
authorized consultant can still reconcile a refund after CRM cancellation
or rejection. The closed case remains absent from My. A failed application
or refund clears an unconfirmed stay proposal in the display. A confirmed
entry and its stay dates remain visible independently of payment.
