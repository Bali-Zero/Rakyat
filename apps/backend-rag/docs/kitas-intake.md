# KITAS holder matching

Drive and WhatsApp use the same extraction and routing stages. A labeled passport
number is routing evidence when the same page identifies the holder and there is
a single consistent pair across the document. In the immigration portal layout,
the passport expiry has its own field. An empty permit validity stays empty.

The Pro worker submits the exact holder name and passport number in the body of
an authenticated POST to Kita. Only a unique, verified passport on a non-deleted
record with the same full name returns a canonical client ID and UUID. Both
duplicates and incomplete evidence require review. A production-only identity
is recorded in the proposal's reason for reconciliation with the local client
table. A local candidate must agree by UUID before it can become the routing
target. Delivery revalidates the identity and uses the existing upload checks.

Rollout covers new extractions. Historical proposals retain their original evidence
until explicitly reprocessed. Verify the worker version on Pro as well as the Fly
API before evaluating a new arrival.
