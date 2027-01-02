"""Why a document waits for a person, in one plain sentence.

Routing keeps its reason in its own words ("sender phone matched the FORWARDER, not the
document subject"). A reviewer needs the question they have to answer. Pure: no I/O.
"""

from __future__ import annotations

from typing import Any

# The routing methods that compared a number printed on the document with the client's card.
_NUMBERS = {
    "passport_number": "passport number",
    "kitas_number": "permit number",
    "npwp": "tax number",
}


def explain(
    entity_resolution: dict[str, Any], clients: list[dict[str, Any]], subject: str | None
) -> str:
    """``clients`` are the live candidates as the reviewer sees them, ``subject`` the name read.

    Each sentence says only what routing really compared: a phone or a folder tells who passed
    the document on, a name is only alike, and a number is named only when a number matched.
    """
    reason = entity_resolution.get("reason")
    reason = reason if isinstance(reason, dict) else {}
    holder = reason.get("kita_holder")
    holder = holder.get("state") if isinstance(holder, dict) else None
    if holder == "name_conflict":
        return "Kita has this passport number under a different name."
    if not clients:
        return "No client in Kita has this name or number."

    names = {client["client_id"]: client["full_name"] or "a client" for client in clients}
    by_method: dict[str, list[str]] = {}
    firms: list[str] = []
    unconfirmed = False
    found_list = entity_resolution.get("candidates")
    for found in found_list if isinstance(found_list, list) else []:
        if not isinstance(found, dict):
            continue
        if found.get("table") == "companies":
            firms.append(str(found.get("name") or "a company"))
        elif found.get("table") == "clients" and found.get("id") in names:
            unconfirmed = unconfirmed or found.get("id_verified") is False
            # One candidate can carry two methods: "sender_phone+fuzzy_full_name".
            for method in str(found.get("method") or "").split("+"):
                kind = "name" if method.startswith("fuzzy_") else method
                who = by_method.setdefault(kind, [])
                if names[found["id"]] not in who:
                    who.append(names[found["id"]])
    sentence = _sentence(by_method, unconfirmed, subject, holder == "exact")
    if firms:
        sentence += f" It can also be a paper of the company {firms[0]}."
    return sentence


def _words(name: str | None) -> list[str]:
    return sorted((name or "").casefold().split())


def _sentence(
    by_method: dict[str, list[str]], unconfirmed: bool, subject: str | None, in_kita: bool
) -> str:
    for method, label in _NUMBERS.items():
        who = by_method.get(method, [])
        if len(who) > 1:
            return f"{len(who)} client cards hold this {label}."
        if who and unconfirmed:
            return f"The {label} is on {who[0]}'s card, but nobody has confirmed it there yet."
        if who:
            return f"The {label} is the one on {who[0]}'s card. Please confirm."
    if in_kita:
        return "Kita knows this permit holder. Choose their card."

    source = "phone" if "sender_phone" in by_method else "folder"
    sent = by_method.get("sender_phone") or by_method.get("folder_name") or []
    alike = by_method.get("name", [])
    if len(sent) > 1:
        return f"{len(sent)} clients share the {source} it came from."
    if sent and (sent == alike or _words(subject) == _words(sent[0])):
        return f"The {source} and the name both point to {sent[0]}. No document number confirms it."
    if sent:
        came = f"It came from the {source} of {sent[0]}"
        if alike:
            return f"{came}, but the name on it looks like {' or '.join(alike)}."
        if subject:
            return f"{came}. The name on it is {subject}."
        return f"{came}. The document does not say whose it is."
    if len(alike) > 1:
        return f"{len(alike)} clients have a name like {subject or 'the one on it'}."
    if alike:
        return f"The name looks like {alike[0]}. No document number confirms it."
    return "A person has to confirm the client."
