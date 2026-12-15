"""Concrete Postgres adapters for the two L7 handoff ports.

Until this module existed, `OrderSnapshotProvider` and `CrmWriter` had exactly
one kind of implementation anywhere in the repository: in-memory fakes inside
`tests/services/garuda_ops/test_crm_handoff.py`. `garuda_ops` was reachable
from no router, no worker and no script — a protocol-only island. Nothing that
happens to a paying customer produced a CRM row, because no code existed that
could write one.

THE ONE THING THAT MAKES THIS ADAPTER DIFFERENT FROM THE FAKE.
`ports.py::CrmWriter` spells out, at length, that `CrmHandoffService` calls
`find_practice_by_source_idempotency_key` and then `create_client_and_practice`
as two separate awaits — check-then-act, not atomic — and that a REAL adapter
must therefore move the idempotency authority into the database rather than
inherit the safety of a single-threaded fake. That is not decoration: an
adapter that merely mirrored the fake would pass every existing test and still
create two CRM practices for one payment under an ordinary outbox retry.

So `create_client_and_practice` never trusts its own prior SELECT. It runs one
transaction that ends in `INSERT ... ON CONFLICT DO NOTHING RETURNING id`
against the partial unique index added by migration 288, and on conflict it
re-reads. The re-read is safe under READ COMMITTED (asyncpg's default, and the
only level this adapter is written for): `ON CONFLICT DO NOTHING` waits on a
concurrent inserter's speculative lock rather than skipping past it blindly, and
the following statement takes a fresh snapshot, so the committed winner IS
visible. Under REPEATABLE READ the re-read could legitimately find nothing —
hence `IdempotencyRaceLost`, which says exactly that instead of pretending a
row vanished.

WHAT IT WILL NOT DO. `clients.full_name` is NOT NULL. If the snapshot carries
no name, this adapter RAISES rather than writing a placeholder: a CRM row
named after an email local-part is worse than a loud failure, because it looks
like data. Likewise a practice whose originating eligibility check has gone
(retention deletion, or an order whose soft `result_id_ref` points nowhere)
yields `None` with an error log naming the missing id, never a half-built
snapshot with invented fields.

WIRED (corrected 2026-11-11 — the NOT WIRED claim below was stale):
`garuda_orders/outbox_handlers.build_handlers` constructs both adapters
inside `CrmHandoffService`, `PracticeReleaseHandler` routes the
`practice_release` outbox job into it, and `_run_garuda_outbox_scheduler`
(main_api.py) drains the queue in prod under
`GARUDA_OUTBOX_CONSUMER_ENABLED` — dispatched jobs measured in prod
2026-11-11. What has never happened is a paid order reaching the
release transition (prod: 3 orders, none paid), so this path has not
yet produced a CRM row. Upstream blockers are owner acts (Xendit
sandbox provisioning, GARUDA_CHECK retention-policy signature).
"""

from __future__ import annotations

import logging
from typing import Any

import asyncpg

from backend.services.garuda_flow import operating_calendar
from backend.services.garuda_flow.intake import CaseType
from backend.services.garuda_ops.ports import OrderSnapshot

logger = logging.getLogger("garuda.ops.adapters_pg")

#: `created_by` on a practice this adapter writes. Not a human address: the
#: CRM's RBAC reads this column, and attributing an automated write to a person
#: would put a name on work they did not do while also handing them the row.
#: It is a real @balizero.com address so the domain-shaped filters elsewhere in
#: the CRM keep working.
CREATED_BY_GARUDA = "garuda@balizero.com"

# Staff-only note (`practices.internal_notes`) on a practice attached to an
# existing client by the typed e-mail alone. No personal data in it.
UNPROVEN_MATCH_NOTE = (
    "Linked by the typed e-mail only, to be confirmed. Hidden from the client "
    "portal until the team confirms it."
)


class MissingCustomerIdentity(ValueError):
    """The snapshot lacks a field the CRM needs to identify the customer.

    Split into cause-specific subclasses on purpose. A single exception raised
    for BOTH a missing name and a missing email cannot be branched on: a caller
    or an alert would have to parse the message string to learn which field was
    absent, and the class name itself would be lying about half its raise sites.
    Catch this base to mean "the snapshot is not identifiable"; catch a subclass
    to act on the specific gap.
    """


class MissingCustomerName(MissingCustomerIdentity):
    """The snapshot had no `customer_full_name` and the CRM requires one."""


class MissingCustomerEmail(MissingCustomerIdentity):
    """The snapshot had no usable `customer_email` to key the CRM client on.

    "Usable" is what migration 166's partial unique index accepts: a non-NULL,
    non-blank address. A snapshot failing that cannot be deduplicated against an
    existing client, so it is refused rather than written as a fresh row that
    would silently double the customer.
    """


class UnknownPracticeType(ValueError):
    """`practice_type_code` matches no row in the `practice_types` catalogue.

    Refused rather than written with a NULL `practice_type_id`, because a
    practice with no type id is not a degraded CRM row — it is an INVISIBLE
    one. Fifteen-odd CRM list, analytics and dashboard queries join
    `practice_types` on `p.practice_type_id = pt.id` with an INNER join
    (crm_practices, crm_clients, crm_analytics, crm_enhanced,
    crm_interactions, crm_shared_memory, ...), so such a row is silently
    dropped from every one of them. The customer would have paid, the row
    would exist, and no surface in the product would show it — the exact
    failure this adapter was written to end.
    """


class IdempotencyRaceLost(RuntimeError):
    """`ON CONFLICT DO NOTHING` skipped the insert and the winner is invisible.

    Under READ COMMITTED this should be unreachable. It is raised rather than
    swallowed so that an adapter accidentally run inside a REPEATABLE READ
    transaction fails loudly instead of silently returning the wrong practice.
    """


def _normalized_email(raw: str) -> str:
    """Match the CRM's own uniqueness expression.

    `migrations_v2/166` created `uq_clients_email_lower_not_blank` over
    `LOWER(BTRIM(email))`, and `crm/assignment.py::find_client_by_email`
    compares against the same expression with the parameter normalized in
    Python. This adapter normalizes identically so the three agree; a lookup
    that used bare `LOWER(email)` would miss a stored address with trailing
    whitespace and cheerfully create a duplicate client.

    `raw` is typed `str`, and `garuda_orders.applicant_email` is `TEXT NOT NULL`
    (migration 284), so today's only real caller cannot pass None. The guard is
    here anyway because `OrderSnapshot.customer_email: str` is a hint rather than
    an enforced invariant: without it a None would surface as a bare
    `AttributeError` from deep inside the adapter, which the caller could not
    distinguish from a genuine bug in the SQL. Returning "" routes it to the same
    `MissingCustomerEmail` a blank address gets — one failure, one name.
    """

    if raw is None:
        return ""
    return raw.strip().lower()


class PostgresOrderSnapshotProvider:
    """Resolves a PR-01 **practice** aggregate id to the CRM prefill data.

    The join is `garuda_practices -> garuda_orders -> garuda_voa_check_results`.
    The middle hop exists because a PR-01 envelope carries only the practice id
    (the port's docstring is explicit that this is not a bare order lookup); the
    last hop exists because purpose, nationality and entry date live on the
    eligibility check, not on the order. `garuda_orders.result_id_ref` is a
    deliberate SOFT reference across lanes (no FK — see migration 284), so that
    hop is a LEFT JOIN and its absence is a real, reportable condition rather
    than a crash.
    """

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get(self, practice_aggregate_id: str) -> OrderSnapshot | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT o.order_id,
                       o.applicant_email,
                       o.applicant_full_name,
                       o.case_type,
                       o.price_idr,
                       o.result_id_ref,
                       r.result_id,
                       r.purpose,
                       r.nationality,
                       r.entry_date
                  FROM garuda_practices AS p
                  JOIN garuda_orders    AS o ON o.order_id = p.order_id
             LEFT JOIN garuda_voa_check_results AS r ON r.result_id = o.result_id_ref
                 WHERE p.practice_id = $1
                """,
                practice_aggregate_id,
            )

        if row is None:
            logger.warning(
                "no practice/order found for practice_aggregate_id=%s",
                practice_aggregate_id,
            )
            return None

        if row["result_id"] is None:
            # The order survives but its eligibility check does not. Retention
            # deletion is the expected cause. Returning a snapshot with guessed
            # purpose/nationality/entry_date would put fiction in the CRM.
            logger.error(
                "practice %s has an order whose eligibility check is gone; "
                "cannot build a snapshot without inventing fields",
                practice_aggregate_id,
            )
            return None

        return OrderSnapshot(
            order_aggregate_id=row["order_id"],
            customer_email=row["applicant_email"],
            customer_full_name=row["applicant_full_name"],
            case_type=row["case_type"],
            purpose=row["purpose"],
            nationality=row["nationality"],
            entry_date=row["entry_date"],
            price_idr=row["price_idr"],
            result_id_ref=row["result_id_ref"],
            # `garuda_voa_check_results` (migration 286) does NOT carry
            # submit_by_date — only the legacy `garuda_voa_checks` table does.
            # It is recomputed here from the ENGINE's own function
            # (`operating_calendar.last_open_day_before`, the exact call
            # `intake.build_verdict` makes for issuance), never re-derived
            # from `published_filing_deadline`: the two are different dates
            # (published D-7 checkpoint vs internal operating-calendar
            # commitment) and asserting their equivalence is how a plausible
            # invention becomes a fact downstream. Issuance-only, mirroring
            # build_verdict; extension snapshots keep None.
            submit_by_date=(
                operating_calendar.last_open_day_before(row["entry_date"])
                if row["case_type"] == CaseType.ISSUANCE.value
                else None
            ),
            assigned_to=None,
        )


class PostgresCrmWriter:
    """Creates the CRM client + practice for one GARUDA order, exactly once."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def find_practice_by_source_idempotency_key(
        self, source_idempotency_key: str
    ) -> int | None:
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT id FROM practices WHERE source_idempotency_key = $1",
                source_idempotency_key,
            )

    async def create_client_and_practice(
        self,
        snapshot: OrderSnapshot,
        *,
        source_idempotency_key: str,
        practice_type_code: str,
    ) -> int:
        # `source_idempotency_key: str` is a HINT, not a check, and a falsy key
        # is wrong in TWO different directions — which is why this is a runtime
        # raise and not a comment. Measured against the real partial index
        # (`WHERE source_idempotency_key IS NOT NULL`):
        #
        #   NULL  -> outside the index, arbitrates against nothing, so one
        #            payment retried N times becomes N practices.
        #   ""    -> INSIDE the index (a blank string is NOT NULL), so it DOES
        #            arbitrate — and every blank-key order in the system
        #            collapses onto ONE shared practice.
        #
        # An earlier version of this comment asserted only the first and
        # claimed a blank string "inserts every single time". That is false,
        # and the collision case it missed is the worse of the two: it is
        # silent AND lossy. Neither is acceptable, so both are refused here.
        if not source_idempotency_key or not source_idempotency_key.strip():
            raise ValueError(
                f"order {snapshot.order_aggregate_id}: source_idempotency_key is "
                "empty; a NULL key escapes the partial unique index and duplicates, "
                "a blank string sits inside it and collides with every other blank "
                "key — refusing before either can happen"
            )

        if not snapshot.customer_full_name or not snapshot.customer_full_name.strip():
            raise MissingCustomerName(
                f"order {snapshot.order_aggregate_id} has no customer_full_name; "
                "refusing to write a CRM client with a fabricated name"
            )

        async with self._pool.acquire() as conn, conn.transaction():
            # BOTH columns, resolved the same way `crm_practices.py` resolves
            # them for a human-created practice. Writing only the CODE and
            # leaving `practice_type_id` NULL was the first draft, and it was
            # wrong twice over: `crm/models.py` declares the column NOT NULL
            # (only `scripts/ci_bootstrap_schema.py` drops that for CI, so no
            # test in this suite could ever have seen the violation), and even
            # where it is nullable the row would be invisible — see
            # `UnknownPracticeType` for the INNER-join census.
            practice_type_id = await conn.fetchval(
                "SELECT id FROM practice_types WHERE code = $1", practice_type_code
            )
            if practice_type_id is None:
                raise UnknownPracticeType(
                    f"practice_type_code={practice_type_code!r} is not in the "
                    "practice_types catalogue; refusing to write a practice that "
                    "every CRM list query would silently drop"
                )

            # The type lookup runs BEFORE the client is created, deliberately:
            # an unknown code then leaves nothing behind at all, not even an
            # orphan client whose only practice was refused.
            client_id, client_created = await self._ensure_client(conn, snapshot)

            # THE COLUMN SET IS NOT A CHOICE — it is read from the canonical
            # writer, `app/routers/crm_practices.py::create_practice`, which is
            # what a real CRM practice looks like. Discovering these one gate
            # finding at a time is how the first version shipped a row that was
            # invisible for a different reason each round; enumerating them
            # against the one writer that defines the contract ends that.
            #
            # `assigned_to` and `created_by` are the two that matter most, and
            # their absence was the same defect as the missing type id wearing
            # a different column: `crm_practices.py` gates every NON-ADMIN read
            # and write on `created_by = me OR assigned_to = me` (:1225, :1749,
            # :2259, :2357, :2422, and the list filter at :1834). A practice
            # with both NULL is reachable by the three CRM admins and by nobody
            # else — so the team member who has to act on the order cannot see
            # it. `assigned_to` follows the canonical fallback chain: the
            # snapshot's own value, else whoever the CLIENT is assigned to.
            #
            # `inquiry_date` is set explicitly rather than left to its DEFAULT
            # now(): that default exists in CI only because
            # `scripts/ci_bootstrap_schema.py` adds it, so relying on it is
            # relying on the test harness.
            #
            # RULED by Zero, 2026-08-26 — the two business calls the previous
            # version of this comment deferred to PENDING-ARMS are now answered,
            # and both use vocabulary the CRM ALREADY has (no new state coined):
            #
            #   status         = 'on_process'  (in STATUS_VALUES, crm_practices.py:283)
            #   payment_status = 'paid'        (in PAYMENT_STATUS_VALUES, :292)
            #
            # `on_process` and not `inquiry`: this row is born from a COMMITTED
            # payment.paid event, after documents were uploaded and money taken.
            # It is also the value the workload queries in `crm/assignment.py`
            # (:520, :559) count as active, so a GARUDA practice correctly loads
            # the person who gets it.
            #
            # `actual_price` and `paid_amount` are set for a reason the ruling
            # implies but does not say, and getting it wrong is silent: the
            # revenue report at `crm_practices.py:1878` ends
            # `WHERE actual_price IS NOT NULL`, so a practice marked `paid` with
            # a NULL actual price is not merely inconsistent — it DISAPPEARS
            # from revenue entirely. The order carries exactly one all-inclusive
            # figure (SM-G04: written once at OP-00, never recomputed or
            # decomposed) and it was collected in full, so quoted, actual and
            # paid are the same number here. That is a copy, not arithmetic.
            # FOR UPDATE: two deliveries for one client must not both
            # read owner NULL and race their routing writes — the loser
            # would overwrite the winner's clients.assigned_to even
            # though its practice INSERT loses the conflict. Locking
            # the client row serializes the read-pick-write per client.
            # A stored owner counts only while they are an active team
            # member: nothing reassigns a client when a member leaves, and
            # a practice owned by someone who no longer logs in is visible
            # to admins only. The client's own owner is left as it is.
            assigned_to = snapshot.assigned_to or await conn.fetchval(
                """
                SELECT CASE WHEN EXISTS (
                           SELECT 1
                             FROM team_members tm
                            WHERE tm.active = true
                              AND LOWER(BTRIM(tm.email)) = LOWER(BTRIM(c.assigned_to))
                       ) THEN c.assigned_to END
                  FROM clients c
                 WHERE c.id = $1
                   FOR UPDATE OF c
                """,
                client_id,
            )
            if not assigned_to:
                # Brand-new customer, or an owner who left: the fallbacks
                # above yield NULL, and a practice with assigned_to NULL +
                # created_by='garuda@balizero.com' is visible to CRM admins
                # only — the team member who must work the order cannot
                # see it (PENDING-ARMS 2026-08-26, PR #5020 conditions).
                # Route it through the SAME department + least-workload
                # strategy as crm/assignment.assign_lead. The owner is
                # recorded on the client ONLY if the practice INSERT below
                # wins (see the win branch): a duplicate delivery that
                # loses the conflict must not move the client to a
                # different member than the one its practice carries.
                assigned_to = await self._pick_assignee(conn, practice_type_code=practice_type_code)

            # WHO MAY SEE THE PRACTICE, decided 2026-12-16: the portal lists every
            # practice of a client whose `client_visible` is true or NULL, and a
            # status change writes client-visible steps and messages on a visible
            # practice. So a practice attached to an EXISTING client by the typed
            # e-mail alone (no proof of the mailbox for this order's own check)
            # is born hidden and carries a staff-only note, until the team makes
            # it visible. A client created by this payment, or proven by the
            # magic link, is unchanged. The proof is computed once, here, and
            # feeds both this flag and the milestone below.
            mailbox_proven = client_created or await self._proof_or_false(conn, snapshot)
            client_visible = mailbox_proven
            internal_notes = None if mailbox_proven else UNPROVEN_MATCH_NOTE

            practice_id = await conn.fetchval(
                """
                INSERT INTO practices
                    (client_id, practice_type_id, practice_type_code, title,
                     quoted_price, actual_price, paid_amount, currency,
                     status, payment_status, assigned_to, created_by,
                     inquiry_date, source_idempotency_key,
                     client_visible, internal_notes)
                VALUES ($1, $2, $3, $4, $5, $5, $5, 'IDR',
                        'on_process', 'paid', $6, $7, now(), $8, $9, $10)
                ON CONFLICT (source_idempotency_key)
                    WHERE source_idempotency_key IS NOT NULL
                    DO NOTHING
                RETURNING id
                """,
                client_id,
                practice_type_id,
                practice_type_code,
                self._title_for(snapshot),
                snapshot.price_idr,
                assigned_to,
                CREATED_BY_GARUDA,
                source_idempotency_key,
                client_visible,
                internal_notes,
            )
            if practice_id is not None:
                if assigned_to:
                    # Win branch only (see _pick_assignee call site): the
                    # routed owner becomes the client's owner so the next
                    # order inherits it, conditional on still being
                    # unassigned under the FOR UPDATE lock held above.
                    await conn.execute(
                        "UPDATE clients SET assigned_to = $1 WHERE id = $2 AND assigned_to IS NULL",
                        assigned_to,
                        client_id,
                    )
                # The canonical writer (crm_practices.py) leaves a
                # client-visible timeline milestone; without it the
                # customer's portal timeline is empty for GARUDA orders
                # (dashboard reads timeline_events). Same tolerance as
                # the canonical writer: a missing table (42P01) during
                # rollout is ignored, anything else is logged.
                #
                # WHO THE STEP IS FOR, decided 2026-12-15: the milestone
                # lands on the CLIENT's portal timeline, so writing it
                # asserts the payer IS that client. That assertion holds
                # only when (a) THIS payment created the client row — the
                # mailbox was typed for the first time and nothing pre-
                # existing was touched — or (b) the typed address was
                # proven against a magic link minted for THIS order's own
                # eligibility check (`_magic_link_proves_mailbox`). A
                # payment that merely MATCHED an existing client's address
                # proves nothing: anyone can type an address into an order
                # form, and the step would land in a stranger's timeline.
                # In that case the practice is still attached exactly as
                # today (client, owner, idempotency) and only the cosmetic
                # step is withheld — one log line naming the practice id
                # and no personal data.
                #
                # Nested transaction = SAVEPOINT, like the canonical
                # writer: without it a missing timeline_events table
                # aborts the OUTER transaction in Postgres, the
                # practice insert rolls back at COMMIT, and this
                # method would return an id that does not exist.
                # The proof for (b) was computed once before the INSERT
                # (`_proof_or_false`, its own savepoint, fail closed), the
                # same value that decides the practice's visibility. Only
                # failures inside the try are tolerated, and only once
                # the savepoint is rolled back:
                # a failure to open, release or roll back the savepoint
                # propagates, or the outer COMMIT would end as a
                # ROLLBACK after this method returned the id.
                # CancelledError is not an Exception and propagates too,
                # undoing the whole handoff.
                milestone = conn.transaction()
                await milestone.start()
                milestone_skipped = False
                try:
                    if mailbox_proven:
                        await conn.execute(
                            """
                            INSERT INTO timeline_events (
                                client_id, practice_id, event_type, title, description,
                                event_date, client_visible, color, created_by
                            )
                            VALUES ($1, $2, 'milestone', $3, $4, NOW(), true, 'info', $5)
                            """,
                            client_id,
                            int(practice_id),
                            "New case started",
                            f"{practice_type_code} started",
                            CREATED_BY_GARUDA,
                        )
                    else:
                        milestone_skipped = True
                except Exception as exc:
                    await milestone.rollback()
                    # The milestone is cosmetic and the paid practice is not.
                    if getattr(exc, "sqlstate", None) == "42P01":
                        logger.warning(
                            "milestone or session-proof table missing; "
                            "milestone skipped for practice %s",
                            int(practice_id),
                        )
                    else:
                        logger.warning(
                            "milestone insert failed (%s); the practice is kept",
                            type(exc).__name__,
                        )
                else:
                    await milestone.commit()
                    if milestone_skipped:
                        # Practice id only — never the address or the name.
                        logger.info(
                            "client-visible milestone skipped for practice %s: "
                            "client not created by this payment and no magic-link "
                            "session proves the mailbox for this check",
                            int(practice_id),
                        )
                return int(practice_id)

            # Lost the race — the database, not this code, decided who won.
            existing = await conn.fetchval(
                "SELECT id FROM practices WHERE source_idempotency_key = $1",
                source_idempotency_key,
            )

            # This check MUST stay inside the transaction. It sat one indent
            # level out, which meant the `async with` exited — COMMITTING the
            # client created above — and only then raised, leaving a committed
            # client with no practice. An orphan customer record, produced by
            # the one path this exception exists for, three lines under a
            # comment promising a refusal "leaves nothing behind at all".
            if existing is None:
                raise IdempotencyRaceLost(
                    "INSERT ... ON CONFLICT DO NOTHING skipped the row for "
                    f"source_idempotency_key={source_idempotency_key!r} but the "
                    "conflicting practice is not visible; this adapter requires "
                    "READ COMMITTED isolation"
                )
        logger.info(
            "practice %s already existed for this payment event; no duplicate created",
            existing,
        )
        return int(existing)

    # -- internals ---------------------------------------------------------

    async def _pick_assignee(
        self, conn: asyncpg.Connection, *, practice_type_code: str
    ) -> str | None:
        """Least-loaded assignable team member, assign_lead's strategy.

        Mirrors `services/crm/assignment.py::assign_lead` (department
        match via PRACTICE_DEPARTMENT_MAP, then any assignable member).
        Constants come from the LIGHT routing module: importing them
        from `services.crm.assignment` would execute `services/crm/
        __init__.py` (LangGraph + app config) inside this adapter.
        Returns None only when no active assignable member exists —
        the practice then keeps assigned_to NULL and stays admin-visible,
        which is the pre-cure state, never a fabricated owner.
        """
        from backend.services.crm_assignment_routing import (
            ASSIGNABLE_ROLES,
            PRACTICE_DEPARTMENT_MAP,
        )

        roles = list(ASSIGNABLE_ROLES)
        placeholders = ", ".join(f"${i + 1}" for i in range(len(roles)))
        department = PRACTICE_DEPARTMENT_MAP.get(practice_type_code)
        if department:
            email = await conn.fetchval(
                f"""
                SELECT tm.email
                FROM team_members tm
                LEFT JOIN practices p ON p.assigned_to = tm.email
                    AND p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')
                WHERE tm.active = true
                  AND tm.role IN ({placeholders})
                  AND LOWER(tm.department) = LOWER(${len(roles) + 1})
                GROUP BY tm.email
                ORDER BY COUNT(p.id) ASC, tm.email
                LIMIT 1
                """,
                *roles,
                department,
            )
            if email:
                return str(email)
        email = await conn.fetchval(
            f"""
            SELECT tm.email
            FROM team_members tm
            LEFT JOIN practices p ON p.assigned_to = tm.email
                AND p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')
            WHERE tm.active = true
              AND tm.role IN ({placeholders})
            GROUP BY tm.email
            ORDER BY COUNT(p.id) ASC, tm.email
            LIMIT 1
            """,
            *roles,
        )
        return str(email) if email else None

    @staticmethod
    def _title_for(snapshot: OrderSnapshot) -> str:
        """No PII: case type and nationality only, never the applicant."""

        return f"GARUDA VOA {snapshot.case_type} ({snapshot.nationality})"

    async def _ensure_client(
        self, conn: asyncpg.Connection, snapshot: OrderSnapshot
    ) -> tuple[int, bool]:
        """Find-or-create the client, with the DATABASE deciding the winner.

        Same shape as the practice insert and for the same reason: two payments
        by the same person arriving together must not create two clients. The
        conflict target is migration 166's partial unique index over
        `LOWER(BTRIM(email))`, which is why the inserted value is normalized
        here rather than compared case-insensitively at read time.

        Returns `(client_id, created)` where `created` is True ONLY when this
        payment's own INSERT won — the information the caller needs to decide
        whether writing a client-visible timeline step is justified (a payment
        that merely MATCHED an existing client has proven nothing about who
        typed the address).
        """

        email = _normalized_email(snapshot.customer_email)
        if not email:
            raise MissingCustomerEmail(
                f"order {snapshot.order_aggregate_id} has no usable customer email"
            )

        client_id: Any = await conn.fetchval(
            """
            INSERT INTO clients (full_name, email)
            VALUES ($1, $2)
            ON CONFLICT (LOWER(BTRIM(email)))
                WHERE email IS NOT NULL AND BTRIM(email) <> ''
                DO NOTHING
            RETURNING id
            """,
            snapshot.customer_full_name,
            email,
        )
        if client_id is not None:
            return int(client_id), True

        client_id = await conn.fetchval(
            "SELECT id FROM clients WHERE LOWER(BTRIM(email)) = $1", email
        )
        if client_id is None:
            raise IdempotencyRaceLost(
                "client insert was skipped by ON CONFLICT but no client with "
                "that email is visible; this adapter requires READ COMMITTED"
            )
        return int(client_id), False

    @classmethod
    async def _proof_or_false(cls, conn: asyncpg.Connection, snapshot: OrderSnapshot) -> bool:
        """The mailbox proof, run in its own savepoint and failing CLOSED.

        Any error of the lookup (the proof table missing, 42P01, included)
        rolls back to the savepoint, so the outer transaction that keeps the
        paid practice is never aborted, and counts as not proven. A failure to
        open, release or roll back the savepoint propagates, as does
        CancelledError (not an Exception).
        """

        proof = conn.transaction()
        await proof.start()
        try:
            proven = await cls._magic_link_proves_mailbox(conn, snapshot)
        except Exception as exc:
            await proof.rollback()
            logger.warning(
                "mailbox proof lookup failed (%s); treated as not proven",
                type(exc).__name__,
            )
            return False
        await proof.commit()
        return proven

    @staticmethod
    async def _magic_link_proves_mailbox(conn: asyncpg.Connection, snapshot: OrderSnapshot) -> bool:
        """Did the payer prove they control the typed mailbox, for THIS check?

        A `garuda_account_sessions` row exists ONLY because someone consumed
        the single-use magic link that was emailed to that address for that
        eligibility check (`magic_link_store.py::exchange` mints it in the
        same statement that atomically burns the token) — so the row proves
        mailbox control at mint time. An EXPIRED session still proves it, so
        `expires_at` is deliberately not filtered. The e-mail comparison
        normalizes both sides: the session stores the address exactly as
        submitted (`magic_link_store.py` documents no case normalization),
        while the CRM keys clients on `LOWER(BTRIM(email))`.

        Fail CLOSED on missing inputs (a snapshot without `result_id_ref`
        proves nothing), and let the LOOKUP's own failure propagate to the
        caller's savepoint (`_proof_or_false`), which counts it as not proven:
        "cannot check" must never read as "proven".
        """

        email = _normalized_email(snapshot.customer_email)
        result_id = snapshot.result_id_ref
        if not email or not result_id:
            return False
        return bool(
            await conn.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1
                      FROM garuda_account_sessions
                     WHERE result_id = $1
                       AND LOWER(BTRIM(email)) = $2
                )
                """,
                result_id,
                email,
            )
        )


__all__ = [
    "CREATED_BY_GARUDA",
    "UNPROVEN_MATCH_NOTE",
    "IdempotencyRaceLost",
    "MissingCustomerEmail",
    "MissingCustomerIdentity",
    "MissingCustomerName",
    "PostgresCrmWriter",
    "PostgresOrderSnapshotProvider",
    "UnknownPracticeType",
]
