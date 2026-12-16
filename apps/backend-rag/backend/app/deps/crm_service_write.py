"""Scoped service-write auth for WA Mirror CRM mutations."""

from __future__ import annotations

import hashlib
import hmac

from fastapi import HTTPException, Request


async def verify_crm_write_key(request: Request) -> str:
    """Validate the WA Mirror CRM service-write key.

    The key is deliberately narrower than ``WA_MIRROR_INTERNAL_KEY``. It is for
    WA Mirror CRM write-backs that are already gate-checked locally on Pro:
    phone-keyed lead upsert and intake document delivery to the canonical Kita
    CRM upload path. The feature remains hard-gated by
    ``WA_MIRROR_CRM_WRITE_ENABLED``.
    """
    from backend.app.core.config import settings as _settings

    if not getattr(_settings, "wa_mirror_crm_write_enabled", False):
        raise HTTPException(status_code=503, detail="crm service-write disabled")
    provided = (request.headers.get("X-CRM-Write-Key") or "").strip()
    configured = (getattr(_settings, "wa_mirror_crm_write_key", None) or "").strip()
    if not configured or not provided or provided != configured:
        raise HTTPException(status_code=401, detail="invalid or missing X-CRM-Write-Key")
    return "wa-mirror-crm-writer@balizero.com"


def intake_attestation(write_key: str, kind: str, scope_id: str | int, key: str) -> str:
    """Hex HMAC-SHA256 of ``kind:scope_id:key`` under the CRM write key.

    ``kind`` is ``client`` or ``company``: an attestation made for one entity
    never verifies on the other, even when both share the same id and key.
    """
    return hmac.new(
        write_key.encode(), f"{kind}:{scope_id}:{key}".encode(), hashlib.sha256
    ).hexdigest()


def require_intake_attestation(
    current_user: dict, kind: str, scope_id: str | int, key: str | None, provided: object
) -> None:
    """Refuse an ``ik:`` intake key on a public route without a valid attestation.

    Service principals (internal routes) are exempt, as are other key prefixes.
    Fails closed when the server has no write key configured.
    """
    if not key or not key.startswith("ik:") or current_user.get("role") == "service":
        return
    from backend.app.core.config import settings as _settings

    configured = (getattr(_settings, "wa_mirror_crm_write_key", None) or "").strip()
    supplied = provided.strip() if isinstance(provided, str) else ""
    if (
        not configured
        or not supplied
        or not hmac.compare_digest(
            supplied.encode(), intake_attestation(configured, kind, scope_id, key).encode()
        )
    ):
        raise HTTPException(status_code=403, detail="intake_key_requires_attestation")


async def verify_related_subject_write(request: Request) -> str:
    """Gate of the related-subject registry: its own flag plus the scoped CRM write key.

    The WA Mirror flag does not open this route; ``RELATED_SUBJECT_REGISTRY_ENABLED``
    does, and it is off by default (503). The key comparison is constant-time.
    """
    from backend.app.core.config import settings as _settings
    from backend.services.crm.related_subjects import REGISTRY_ACTOR

    if not getattr(_settings, "related_subject_registry_enabled", False):
        raise HTTPException(status_code=503, detail="related subject registry disabled")
    provided = (request.headers.get("X-CRM-Write-Key") or "").strip().encode()
    configured = (getattr(_settings, "wa_mirror_crm_write_key", None) or "").strip().encode()
    if not configured or not provided or not hmac.compare_digest(provided, configured):
        raise HTTPException(status_code=401, detail="invalid or missing X-CRM-Write-Key")
    return REGISTRY_ACTOR
