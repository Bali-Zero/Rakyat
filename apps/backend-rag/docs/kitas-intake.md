# KITAS holder matching

Drive and WhatsApp use the same extraction and routing stages. A labeled passport
number is routing evidence when the same page identifies the holder and there is
a single consistent pair across the document. In the immigration portal layout,
the passport expiry has its own field. An empty permit validity stays empty.

The Pro worker sends per-request keyed proofs of the exact holder name and passport
in an authenticated POST to Kita. The original name and passport stay on Pro
during routing. Kita compares the proofs against its own records. Only a unique, verified passport on a non-deleted
record with the same full name returns a canonical client ID and UUID. Both
duplicates and conflicting identity evidence require review. When Kita has no
matching passport, existing independent permit and sender routing still apply.
A temporary lookup failure retries through the worker. A production-only identity
is recorded in the proposal's reason for reconciliation with the local client
table. A local candidate must agree by UUID before it can become the routing
target. Delivery revalidates the identity and uses the existing upload checks.

Rollout covers new extractions. Historical proposals retain their original evidence
until explicitly reprocessed. Deploy Fly first and verify that the lookup rejects anonymous requests and resolves
a known holder with the Pro credential. Then roll out the Pro approval API and workers
together. Check a new arrival from each source.

Fly requires PostgreSQL 11 or later for `sha256(bytea)`. Set
`WA_MIRROR_CRM_WRITE_ENABLED=true` on Fly and configure its
`WA_MIRROR_CRM_WRITE_KEY`. A disabled flag returns 503; an absent or incorrect
credential cannot authenticate.

The Pro approval API and every worker running routing or approval require a valid
lookup credential. Without it, the API returns HTTP 503 on complete pairs and the
worker retries routing without consuming attempts. The reader can receive the credential through
`INTAKE_KITAS_LOOKUP_KEY` for the identity lookup alone. The worker can also
use its existing CRM service configuration. These values must match the scoped
secret on Fly. The reader uses that setting only for the lookup. The underlying
credential also authorizes internal CRM writes on Fly, so protect it as a write
credential. The local upload and phone-upsert functions never read the lookup setting.

Identification and delivery have separate requirements. A confirmed holder
with a missing, inconsistent or multiply owned phone can be identified by
passport and UUID. The existing upload ownership check still requires a single
coherent phone anchor. Reconcile the phone before retrying the delivery.

A signed-off local document can have a pending Fly delivery. The audit status
`holder_lookup_unavailable` means the lookup failed during delivery. After Fly
recovers, an authorized operator can retry the delivery leg with
`crm_delivery.deliver_committed_to_crm` on Pro, passing the original queue ID,
approved commit plan and commit result, including the original idempotency key
and local document ID. The service checks for an existing Drive link and
revalidates the holder and local UUID before uploading. The audit records the
outcome. A changed identity instead produces `identity_unresolved` and requires
reconciliation before delivery.

On a mixed portal and card PDF, a portal page with blank permit validity can leave
the permit expiry empty. A reviewer can verify the date on the issued card.

## Approval when the selected client differs

When a unique KITAS holder exists in Kita, approval checks the reviewed name and
passport against Kita and the selected local client's UUID in the filing
transaction. Selecting another client or clearing the confirmed identity returns
HTTP 409. Select the holder's record or reconcile the identity, then retry the
same claim. An unavailable lookup returns HTTP 503. Both responses leave the
proposal claimed and record the blocked attempt without filing a document. The
same rule applies to automatic and batch approvals. Delivery checks the identity
again before uploading.

If Kita confirms the holder but Pro has no matching local UUID, keep the
proposal in review until the local client record is reconciled. With a complete
KITAS identity pair, register a genuinely new client through the normal Clients
workflow. The review form uses only passport fields for passport number and expiry.


If a client merge or passport renewal invalidates an already confirmed
proposal, approval will continue to return 409. Reconcile the source identity
and use the normal authorized rejection and re-ingestion workflow to obtain a
fresh proposal. The review API has no reprocess endpoint. This recovery does
not require deleting the source document.

## Review session authority on Pro

Every review API route validates the interactive access token locally and checks
the same token against the fixed first-party Fly session authority on each request.
Fly checks revocation and active membership. Pro binds the returned staff identity
to the signed subject, email and role before the route can access proposals.
The review queue, document bytes, proposed targets and claim data remain on Pro.
Cookie mutations require the CSRF cookie and header. The reader denies access if
the authority is unavailable. The loopback readiness route checks local database
connectivity independently of the caller's staff session.
