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


def source_guidance() -> str:
    """Only attached when a dated reference actually survived the package cap."""
    return (
        "\n\nUse the relevant official reference for its stated scope. Distinguish actors, "
        "filing stages and conditions. Never present an item limited to a specific duration "
        "or zone as universal. If the route is unclear, give the common items first, "
        "then separate the conditional item and ask for the missing detail. "
        "Distinguish tax registration from account access and never assume the applicant "
        "has a NIK. For company ownership check the activity before concluding. "
        "Name the relevant agency or regulation and article briefly in the reply."
    )
