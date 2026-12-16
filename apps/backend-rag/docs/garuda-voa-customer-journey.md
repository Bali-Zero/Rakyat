# Visa on Arrival correspondence

The two private links serve different purposes. The one-time email opens the
application confirmation screen. The portal invitation sets up the client
account. Neither action authorises a payment. Only the existing Garuda
invitation uses the VOA variant of the shared portal sender.

The customer templates cover access, portal setup, checkout, receipt, failed
or expired checkout, two refund paths, application intake and seven practice
updates. They share a fluid table, system fonts, inbox preview and one primary
action. No message loads a remote image. The notification adapter retains its
delivery classification. Staff notices are separate. A portal invitation
requires the paid event, order and visible case to agree on the current
mailbox. A mismatch is held for reconciliation. A refund suppresses a
queued invitation or practice update. An older hold cannot trigger an email
about a new request, even when both holds use the same reason. Only the
latest customer-facing practice transition can send an update, including
when a second resume revisits the same stage.

A browser return is a request to recheck status. It never establishes a
successful charge. The tracker offers no repeat payment while confirmation is
pending or online payments are disabled. The order total is never a refund
amount. A charge visible at the bank needs checking before another attempt.

The browser retrieves the original quote when available. An email opened on
another device can lack the original check cookie. The order service remains
responsible for the payable amount. A passport image is optional and manual
corrections do not require a fresh upload.

Exercise the customer mail tests and outbox state tests against an isolated
migrated test database. Preview email locally with synthetic links and never
send these examples. Browser tests cover expired links, correction and retry,
payment observation, current milestones, delivery and the assisted path.

## Document requests in Kita and My

From Received, In review or Submitted, the consultant can request a passport
identity page, portrait, ticket or current permit. These actions require a
paid, visible CRM case tied to the payment event and a mailbox confirmation
for the same check. The CRM assignee or a CRM administrator must also have
access to the GARUDA practice. The same two checks apply when resuming.
A GARUDA administrator does not gain CRM permissions from that role.
Generic holds keep their existing behaviour.

The case, document request, GARUDA hold, journal and email job commit together.
My shows the instructions and an upload control under Process. Uploading a
file gives the next action to the team. The consultant checks the file in
the CRM, marks it verified, refreshes the document status in Kita and resumes
the case. Rejecting a file lets the traveller replace it on the same request.
Only a verified, visible file from the active request can release the hold.
A hold after submission returns to Submitted. Earlier holds return to In review.

The staff detail response includes an optional document_request object for
these holds. Its status is pending, uploaded, rejected, verified or unavailable.
The CRM practice_id is present only for the CRM owner or administrator.
No file URL or private note is copied into My. If the team hides a case
after a request, the portal omits its slots and a previously opened client
upload form can no longer submit to that case.

The integration test uses a signed-in client fixture, the real HTTP upload
route, a disposable database, in-memory document storage and intercepted
notifications. It tests interruption, retry, rejection and replacement. The
current slot must match the verified file by client, practice and document
type. These document transitions do not mark a CRM case completed or accrue
a staff bonus. Immigration decisions and delivery remain in the VOA tracker.
