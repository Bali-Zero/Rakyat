# Garuda VOA checkout

The gated journey starts at `/visa/voa`. Verify the companion web redirect
from `/voa-garuda` before sharing that address. The result is an eligibility
check. Immigration decides the application.

## Midtrans preparation

The following profile describes the intended **disabled** state. It is not
loaded automatically. Keep both services' live switches off and leave the
server credential unset. Do not change a running deployment's provider
selector while it has outstanding payments.

| Service   | Setting                   | Prepared value |
| --------- | ------------------------- | -------------- |
| Order API | `GARUDA_PAYMENT_PROVIDER` | `midtrans`     |
| Order API | `GARUDA_PAYMENTS_LIVE`    | `false`        |
| Mouth     | `GARUDA_PAYMENTS_LIVE`    | `false`        |

With this profile the browser offers the visa desk and never mounts the
applicant form. The API does not fall back to another provider when the
selected provider has no key. Production refuses new checkout requests
through a sandbox adapter. Existing order status remains authoritative.

## Offline proof

The test `test_midtrans_preview_uses_the_reviewed_total_once` in
`backend/tests/services/garuda_orders/test_funnel_end_to_end_http.py` uses
a disposable migrated test database and a mocked Snap transport. It checks
that the submitted amount equals the accepted quote and that repeating the
request creates no second transaction. The wiring tests in
`backend/tests/setup/test_api_process_wires_the_state_its_routers_read.py`
exercise the selector with no key and a synthetic sandbox key.

A new order requires the current catalogue amount to match the reviewed
quote. A mismatch returns `PRICE_UNRESOLVABLE` so the traveller can check
again. A new live Snap handoff uses the provider's transaction URL. Browser
return is never proof of payment. A fresh Midtrans session cannot be resumed
through the legacy invoice lookup.

## Overlapping requests

The API commits the order, price and browser reservation before contacting
the provider. A second transaction takes an advisory lock for that order,
checks the reservation and state again, and gives the provider call ten
seconds. Competing requests release their connection between checks and
return a retryable error after twelve seconds of contention. The winning
transaction saves the checkout session, notice and replay together.

A retry after a transport failure uses the provider key from the original
order creation event, even if a new tab supplies a different browser key.
The integration tests use synthetic providers for concurrent requests,
interruption and cancellation. They do not certify a live payment provider.
