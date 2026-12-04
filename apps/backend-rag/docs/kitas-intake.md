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
until explicitly reprocessed. Verify the worker version on Pro as well as the Fly
API before evaluating a new arrival.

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
