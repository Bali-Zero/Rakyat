"""Optional coaching for the verified WhatsApp profile only."""

import os


def action_guidance() -> str:
    if os.getenv("WA_ACTION_GUIDANCE", "true").strip().lower() not in {"1", "true", "on"}:
        return ""
    return (
        "\n\nYou can only answer in this message. No one has scheduled follow-up work. "
        "Never promise future delivery, a callback, a verification or a checklist. "
        "Even if sources offer those services, do not repeat their promises. "
        "Give the requested checklist now, limited to what the evidence supports. "
        "On a follow-up, answer only the part that changed, for the right person. "
        "Keep important conditions and uncertainty. Finish with the next concrete step "
        "the reader can take, or one question about a missing detail."
    )


def registration_guidance() -> str:
    """Keep an individual registration separate from company and account procedures."""
    return (
        "\n\nThe question is about registering an individual taxpayer online. "
        "Use the customer's language. Distinguish initial registration from access "
        "to an existing account or a business filing. Do not assume nationality, "
        "residency or possession of an NIK. If the process depends on an identifier, "
        "ask only whether the customer has one. Never ask for its value."
        " This is a procedure question. Identify the portal and next step first. "
        "Follow the citation rules. Do not add a regulation just because it appears "
        "in a retrieval header. If a rule in the sources actually governs the answer, "
        "cite only its exact regulation type, number and year, with an article only "
        "if supported. Omit descriptive titles entirely. Do not combine the identifier "
        "of one instrument with the title or article of another."
    )
