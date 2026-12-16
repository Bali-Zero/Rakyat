"""Canonical "is this document currently visible to the client" predicate.

One definition, reused by every portal-facing read of `documents`:
- the vault (`_mixins/documents.py`: get_documents, download_document,
  soft_delete_document, restore_document)
- the dashboard/visa-tab/company-tab/timeline reads (`_mixins/dashboard.py`)

Migration `db/migrations_v2/236_portal_documents_purpose_softdelete.sql`
introduced client-initiated soft-delete (`deleted_at`) and its own comment
states the intended invariant ("The vault list query filters
`deleted_at IS NULL`") — but only updated the ONE consumer it named. The team
archive flag (`is_archived`, older, pre-dating that migration) was never
backfilled into the dashboard reads either. Both flags left the same fixed
shape of bug: a document archived by the team or trashed by the client
correctly disappeared from the vault and correctly 404'd on download, but
kept counting in the dashboard tile and kept listing in the visa tab, the
company tab, and the activity timeline — a ghost document that 404s if the
client clicks it.

Use `document_visibility_clause()` in every new/edited query instead of
writing the three conditions out by hand, so there is one filter and not a
second dialect that drifts again the next time this table grows a fourth
"is this document currently hidden" flag.

The fourth flag: the team's delete route writes `status = 'deleted'` and
nothing else (`services/crm/admin_document_visibility.py` names the two kinds
of deletion). A document the team deleted is gone for the team's own readers,
so it is gone here too; the condition is that module's, not a second copy.
"""

from __future__ import annotations

from backend.services.crm.admin_document_visibility import (
    admin_document_not_team_deleted_clause,
)


def document_visibility_clause(alias: str = "") -> str:
    """Return the SQL predicate for "this document is currently visible to
    the client": not team-hidden, not client-hidden, not team-archived,
    not deleted by the team.

    Args:
        alias: optional table alias (e.g. "d") used in the query the
            predicate is spliced into. Empty string when the query selects
            from `documents` unaliased.

    Returns:
        A SQL fragment with no leading/trailing "AND" — splice it in with
        " AND " on both sides, or use it as the sole WHERE body.
    """
    prefix = f"{alias}." if alias else ""
    return (
        f"{prefix}client_visible = true"
        f" AND {prefix}deleted_at IS NULL"
        f" AND COALESCE({prefix}is_archived, FALSE) = FALSE"
        f" AND {admin_document_not_team_deleted_clause(alias)}"
    )


def practice_visible_clause(alias: str = "", table: str = "documents") -> str:
    """Return the SQL predicate for "the practice this row belongs to is not hidden".

    Owner rule (Q16): a practice with ``client_visible = false`` shows the client nothing,
    documents and timeline steps included. Only ``false`` hides: NULL and true stay visible,
    and so does a row with no practice (``practice_id`` NULL, or an id no practice carries).
    It is a NOT EXISTS on ``practice_id``, so it works with or without a join to practices.

    Args:
        alias: the alias of the row's table in the query, or "" when it is unaliased.
        table: the table name used when there is no alias ("documents", "timeline_events").
            Both are constants written in code, never request data.
    """
    prefix = f"{alias or table}."
    return (
        "NOT EXISTS (SELECT 1 FROM practices hp"
        f" WHERE hp.id = {prefix}practice_id AND hp.client_visible IS FALSE)"
    )


def message_visible_clause(alias: str = "") -> str:
    """Return the SQL predicate for "this portal message may be shown to the client".

    An automatic message about a practice hidden from the client is not shown: it would name a
    practice the client must not see. It is automatic when ``is_system_generated`` is true. The
    status messages written before 2026-09-25 do not carry that mark: one is recognised by all of
    its date, its direction and the whole sentence the program composed from its own subject, so
    that nothing a person wrote is taken for one. Every other message is a person's and stays
    visible whatever its practice, NULL in the mark included.
    What such a message says of its practice is withheld where it is selected, in
    ``_mixins/messaging.py``.

    Args:
        alias: the alias of ``portal_messages`` in the query, or "" when it is unaliased.
    """
    prefix = f"{alias}." if alias else ""
    unmarked_status = (
        f"{prefix}created_at < TIMESTAMPTZ '2026-09-25 00:00:00+00'"
        f" AND {prefix}direction = 'team_to_client'"
        f" AND {prefix}subject LIKE 'Status update: %'"
        f" AND starts_with({prefix}content, 'Your ' || substr({prefix}subject, 16)"
        " || ' status has been updated to ')"
    )
    return (
        f"(NOT (COALESCE({prefix}is_system_generated, FALSE) OR COALESCE({unmarked_status}, FALSE))"
        f" OR {practice_visible_clause(alias, 'portal_messages')})"
    )


__all__ = ["document_visibility_clause", "message_visible_clause", "practice_visible_clause"]
