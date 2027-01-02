"""Why a document waits for a person, in one plain sentence.

Routing keeps its reason in its own words ("sender phone matched the FORWARDER, not the
document subject"). A reviewer needs the question they have to answer. Pure: no I/O.
"""

from __future__ import annotations

from typing import Any

_PHONE, _FOLDER, _HOLDER = "sender_phone", "folder_name", "canonical_holder_uuid"


def _and(names: list[str]) -> str:
    return " and ".join(names) if len(names) < 3 else f"{len(names)} clients"


def explain(
    entity_resolution: dict[str, Any], clients: list[dict[str, Any]], subject: str | None
) -> str:
    """``clients`` are the live candidates as the reviewer sees them, ``subject`` the name read."""
    reason = entity_resolution.get("reason")
    reason = reason if isinstance(reason, dict) else {}
    holder = reason.get("kita_holder")
    holder = holder.get("state") if isinstance(holder, dict) else None
    if holder == "name_conflict":
        return "Kita has this passport number under a different name."
    if holder == "exact":
        return "Kita knows this permit holder. Choose their card."
    if not clients:
        return "No client in Kita has this name or number."

    names = {client["client_id"]: client["full_name"] or "a client" for client in clients}
    by_method: dict[str, list[str]] = {}
    for found in entity_resolution.get("candidates") or []:
        if isinstance(found, dict) and found.get("id") in names and found.get("table") == "clients":
            who = by_method.setdefault(str(found.get("method") or ""), [])
            if names[found["id"]] not in who:
                who.append(names[found["id"]])
    source = "phone" if _PHONE in by_method else "folder" if _FOLDER in by_method else None
    sent = by_method.pop(_PHONE, []) or by_method.pop(_FOLDER, [])
    alike = [
        name for method, who in by_method.items() if method.startswith("fuzzy") for name in who
    ]
    numbered = [
        name for method, who in by_method.items() if not method.startswith("fuzzy") for name in who
    ]
    about = subject or "someone else"

    if numbered:
        if len(numbered) > 1:
            return f"{len(numbered)} client cards hold this document number."
        return f"The document number is {numbered[0]}'s, but the name or the sender does not agree."
    if reason.get("sender_subject_mismatch"):
        like = f" The name looks like {_and(alike)}." if alike else ""
        where = "came from the phone" if source == "phone" else "was in the folder"
        return f"The document is about {about}, but it {where} of {_and(sent)}.{like}"
    if sent and alike:
        return (
            f"The {source} and the name both point to {_and(sent)}. No document number confirms it."
        )
    if sent:
        if len(sent) > 1:
            return f"{len(sent)} clients share the {source} it came from."
        where = "from the phone" if source == "phone" else "from the folder"
        return f"It came {where} of {sent[0]}. The document does not say whose it is."
    if len(alike) > 1:
        return f"{len(alike)} clients have a name like {subject or 'this one'}."
    if alike:
        return f"The name looks like {alike[0]}. No document number confirms it."
    return "A person has to confirm the client."
