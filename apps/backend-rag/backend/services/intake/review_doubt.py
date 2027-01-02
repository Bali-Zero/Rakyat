"""Why a document waits for a person, in plain words.

Routing keeps its reason in its own words ("sender phone matched the FORWARDER, not the
document subject"). A reviewer needs what was read and what matched. This module says only that:
every name that was read, with its role on the paper, and what each card has in common with it.
It draws no conclusion, and it never says that something is missing: a name it does not know
about would turn that into a false sentence. Pure: no I/O.
"""

from __future__ import annotations

import ast
from typing import Any

# What each routing method compared. A method that is not here is never put into words.
_MATCHED = {
    "passport_number": "same passport number",
    "kitas_number": "same permit number",
    "npwp": "same tax number",
    "canonical_holder_uuid": "Kita names this client as the permit holder",
    # True whoever wrote: in a direct chat the number is the client's also when we sent the file.
    "sender_phone": "the WhatsApp number is this client's",
    "client_id_hint": "the WhatsApp number is this client's",
    "folder_name": "similar folder or file name",
    "fuzzy_full_name": "similar name",
    "nib": "same NIB",
    "npwp_company": "same tax number",
    "akta_pendirian_no": "same deed number",
    "sk_menhumkam_no": "same decree number",
    "fuzzy_company_name": "similar name",
}
_CLIENT_NUMBERS = {"passport_number", "kitas_number", "npwp"}
# What Kita answered about the passport number of a stay permit (``kitas_holder``).
_KITA = {
    "name_conflict": "The card with this passport number in Kita does not have exactly this name.",
    "ambiguous": "More than one card in Kita has this passport number.",
    # Not confirmed there, or a card without a uuid: the sentence is true for both.
    "unverified": "This passport number is on a card in Kita that somebody still has to check.",
    "invalid": "Kita could not check the passport number.",
}
# Every field of ``extract.DOC_TYPE_FIELDS`` that names a person or a company, and its role.
NAME_ROLES = {
    "name": "name",
    "full_name": "name",
    "account_holder": "account holder",
    "payer_name": "payer",
    "spouse_names": "spouses",
    "members": "family members",
    "parents": "parents",
    "company_name": "company",
    "directors": "directors",
    "commissioners": "commissioners",
    "sponsor": "sponsor",
}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _texts(value: Any) -> list[Any]:
    """The texts of one field: a text, a list of them, or such a list written out as text."""
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, str) and value.startswith("["):
        # A model that gives a list for a single name leaves "['Ada', 'Bo']" behind.
        try:
            value = ast.literal_eval(value)
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            return [value]
    if isinstance(value, list):
        return [one.get("value") if isinstance(one, dict) else one for one in value]
    return [value]


def names_read(fields: dict[str, Any]) -> dict[str, list[str]]:
    """Every name the extraction read, by its role on the paper."""
    read: dict[str, list[str]] = {}
    for key, role in NAME_ROLES.items():
        for one in _texts(fields.get(key)):
            name = " ".join(one.split()) if isinstance(one, str) else ""
            if name and name not in read.get(role, []):
                read.setdefault(role, []).append(name)
    return read


def _in_common(found: list[dict[str, Any]], table: str, card_id: Any) -> str:
    facts: list[str] = []
    for one in found:
        if one.get("table") != table or one.get("id") != card_id:
            continue
        # One candidate can carry two methods: "sender_phone+fuzzy_full_name".
        for method in str(one.get("method") or "").split("+"):
            fact = _MATCHED.get(method)
            if fact and method in _CLIENT_NUMBERS and one.get("id_verified") is False:
                fact += " (nobody has confirmed it on the card yet)"
            if fact and fact not in facts:
                facts.append(fact)
    return ", ".join(facts) or "suggested card"


def explain(
    entity_resolution: dict[str, Any],
    clients: list[dict[str, Any]],
    names: dict[str, list[str]],
    *,
    has_this_type: int | None = None,
) -> str:
    """``clients`` are the live candidates the reviewer can choose, ``names`` those read.

    ``has_this_type``: the client on whose card routing saw a document of this type.
    """
    said = []
    if names:
        read = "; ".join(f"{role} {', '.join(found)}" for role, found in names.items())
        said.append(f"Read on it: {read}.")
    reason = entity_resolution.get("reason")
    holder = reason.get("kita_holder") if isinstance(reason, dict) else None
    if isinstance(holder, dict) and holder.get("state") in _KITA:
        said.append(_KITA[holder["state"]])

    found = [c for c in _list(entity_resolution.get("candidates")) if isinstance(c, dict)]
    people = {client["client_id"]: client["full_name"] for client in clients}
    firms = {c.get("id"): c.get("name") for c in found if c.get("table") == "companies"}
    for table, cards, kind, nameless in (
        ("clients", people, "", "Client without a name"),
        ("companies", firms, "company", "Company without a name"),
    ):
        for card_id, name in cards.items():
            twin = list(cards.values()).count(name) > 1
            marks = ", ".join(filter(None, [kind, f"card {card_id}" if twin else ""]))
            card = (name or nameless) + (f" ({marks})" if marks else "")
            facts = _in_common(found, table, card_id)
            if table == "clients" and card_id == has_this_type:
                facts += ", a document of this type was on the card when this one was read"
            said.append(f"{card}: {facts}.")
    return " ".join(said)
