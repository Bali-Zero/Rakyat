"""Private Client Portal video guides service (Cloudflare R2 presigned URLs)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from pydantic import SecretStr

from backend.app.core.config import settings

_R2_ENDPOINT_RE = re.compile(r"^https://[0-9a-f]{32}\.r2\.cloudflarestorage\.com$")
_MIN_TTL_SECONDS = 60
_MAX_TTL_SECONDS = 600
_DEFAULT_TTL_SECONDS = 300


class PortalMediaNotFoundError(LookupError):
    """Raised when the requested video guide ID is not in the portal catalog."""


class PortalMediaUnavailableError(RuntimeError):
    """Raised when R2 signing configuration is absent or invalid."""


@dataclass(frozen=True)
class PortalVideoGuide:
    """Metadata and private R2 object keys for one portal explainer video."""

    video_id: str
    title: str
    summary: str
    category: str
    duration_sec: float
    milestone_tags: tuple[str, ...]
    video_key: str
    poster_key: str

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize client-safe metadata without exposing raw R2 keys."""
        return {
            "video_id": self.video_id,
            "title": self.title,
            "summary": self.summary,
            "category": self.category,
            "duration_sec": self.duration_sec,
            "milestone_tags": list(self.milestone_tags),
        }


_PORTAL_VIDEO_GUIDES: tuple[PortalVideoGuide, ...] = (
    PortalVideoGuide(
        video_id="PTL-01",
        title="Welcome & Live Milestones",
        summary="How to track each immigration, company, and tax milestone live inside your portal.",
        category="onboarding",
        duration_sec=18.21,
        milestone_tags=("inquiry", "in_progress", "completed"),
        video_key="portal/ptl-01/PTL-01_portal-welcome-live-milestones_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-01/PTL-01_portal-welcome-live-milestones_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-02",
        title="Encrypted Document Vault",
        summary="Where to upload passport scans and supporting files safely in your portal vault.",
        category="documents",
        duration_sec=18.75,
        milestone_tags=("waiting_documents", "uploaded", "verified"),
        video_key="portal/ptl-02/PTL-02_portal-encrypted-document-vault_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-02/PTL-02_portal-encrypted-document-vault_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-03",
        title="Immigration Biometrics Day",
        summary="What to bring and what happens at the immigration office for photo and fingerprints.",
        category="visa",
        duration_sec=18.33,
        milestone_tags=("submitted_to_gov", "on_process"),
        video_key="portal/ptl-03/PTL-03_portal-biometrics-day-immigration_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-03/PTL-03_portal-biometrics-day-immigration_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-04",
        title="Reading Your e-Visa & ITAS PDF",
        summary="How to check key dates, stay limits, and sponsor details on your issued visa PDF.",
        category="visa",
        duration_sec=18.29,
        milestone_tags=("approved", "completed"),
        video_key="portal/ptl-04/PTL-04_portal-reading-evisa-itas-pdf_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-04/PTL-04_portal-reading-evisa-itas-pdf_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-05",
        title="PT PMA Incorporation Milestones",
        summary="Step-by-step path from deed signing through AHU approval and OSS registration.",
        category="company",
        duration_sec=18.58,
        milestone_tags=("in_progress", "submitted_to_gov"),
        video_key="portal/ptl-05/PTL-05_portal-pt-pma-incorporation-milestones_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-05/PTL-05_portal-pt-pma-incorporation-milestones_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-06",
        title="Quarterly LKPM Reporting Workflow",
        summary="How quarterly investment realization reports are prepared, reviewed, and filed via OSS.",
        category="compliance",
        duration_sec=18.62,
        milestone_tags=("lkpm", "compliance"),
        video_key="portal/ptl-06/PTL-06_portal-quarterly-lkpm-workflow_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-06/PTL-06_portal-quarterly-lkpm-workflow_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-07",
        title="CoreTax Receipts & Filing Deadlines",
        summary="How to read CoreTax filing receipts and stay ahead of monthly and annual tax deadlines.",
        category="tax",
        duration_sec=18.79,
        milestone_tags=("tax", "compliance"),
        video_key="portal/ptl-07/PTL-07_portal-coretax-receipts-deadlines_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-07/PTL-07_portal-coretax-receipts-deadlines_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-08",
        title="Government PNBP vs Advisory Billing",
        summary="How official government billing codes differ from advisory invoices in your portal.",
        category="billing",
        duration_sec=18.83,
        milestone_tags=("payment_pending", "waiting_payment"),
        video_key="portal/ptl-08/PTL-08_portal-pnbp-vs-advisory-billing_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-08/PTL-08_portal-pnbp-vs-advisory-billing_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-09",
        title="KITAS Renewal 60 Days Early",
        summary="Why starting your stay permit renewal 60 days ahead avoids overstay penalties.",
        category="visa",
        duration_sec=17.88,
        milestone_tags=("renewal", "visa"),
        video_key="portal/ptl-09/PTL-09_portal-kitas-renewal-60-days-early_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-09/PTL-09_portal-kitas-renewal-60-days-early_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-10",
        title="SKTT Bali Residence Certificate",
        summary="When a local residence certificate is required after your ITAS is issued in Bali.",
        category="visa",
        duration_sec=18.79,
        milestone_tags=("sktt", "completed"),
        video_key="portal/ptl-10/PTL-10_portal-sktt-bali-residence-certificate_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-10/PTL-10_portal-sktt-bali-residence-certificate_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-11",
        title="Onboarding Local Staff & BPJS",
        summary="Steps to enroll Indonesian employees in health and employment social security.",
        category="company",
        duration_sec=18.67,
        milestone_tags=("company", "compliance"),
        video_key="portal/ptl-11/PTL-11_portal-onboarding-local-staff-bpjs_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-11/PTL-11_portal-onboarding-local-staff-bpjs_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-12",
        title="Corporate Bank Account Preparation",
        summary="Documents and signatory steps needed before visiting a bank to open a corporate account.",
        category="company",
        duration_sec=18.46,
        milestone_tags=("company", "waiting_documents"),
        video_key="portal/ptl-12/PTL-12_portal-corporate-bank-account-prep_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-12/PTL-12_portal-corporate-bank-account-prep_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-13",
        title="Company Amendments (AHU & OSS)",
        summary="How shareholder, director, or KBLI updates are coordinated across notary deed, AHU, and OSS.",
        category="company",
        duration_sec=18.83,
        milestone_tags=("company", "submitted_to_gov"),
        video_key="portal/ptl-13/PTL-13_portal-company-amendments-ahu-oss_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-13/PTL-13_portal-company-amendments-ahu-oss_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-14",
        title="Property Due Diligence Upload",
        summary="Which land certificates, zoning extracts, and permits to upload before signing a deposit.",
        category="property",
        duration_sec=18.29,
        milestone_tags=("property", "waiting_documents"),
        video_key="portal/ptl-14/PTL-14_portal-property-due-diligence-upload_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-14/PTL-14_portal-property-due-diligence-upload_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-15",
        title="Exiting Cleanly (EPO & ERP)",
        summary="How onshore Exit Permit Only (EPO, filed in Indonesia) and offshore stay-permit termination (ERP Tidak Kembali / TSP, filed from abroad) close an active stay permit cleanly.",
        category="visa",
        duration_sec=18.75,
        milestone_tags=("visa", "completed"),
        video_key="portal/ptl-15/PTL-15_portal-exiting-cleanly-epo-erp_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-15/PTL-15_portal-exiting-cleanly-epo-erp_Web_1080p_16x9.jpg",
    ),
    PortalVideoGuide(
        video_id="PTL-16",
        title="Urgent Bali Support",
        summary="When and how to reach our Kerobokan case officers for time-sensitive travel or compliance help.",
        category="support",
        duration_sec=17.46,
        milestone_tags=("support", "urgent"),
        video_key="portal/ptl-16/PTL-16_portal-urgent-kerobokan-support_Web_1080p_16x9.mp4",
        poster_key="posters/portal/ptl-16/PTL-16_portal-urgent-kerobokan-support_Web_1080p_16x9.jpg",
    ),
)

_GUIDE_BY_ID: dict[str, PortalVideoGuide] = {
    guide.video_id: guide for guide in _PORTAL_VIDEO_GUIDES
}


def _unwrap_secret(value: SecretStr | str | None) -> str:
    if isinstance(value, SecretStr):
        return value.get_secret_value().strip()
    if isinstance(value, str):
        return value.strip()
    return ""


def _validate_r2_endpoint(raw_endpoint: str) -> str:
    normalized = raw_endpoint.strip().rstrip("/")
    if not _R2_ENDPOINT_RE.fullmatch(normalized):
        raise PortalMediaUnavailableError("Invalid portal media endpoint configuration")
    return normalized


@lru_cache(maxsize=4)
def _get_cached_r2_client(endpoint: str, access_key: str, secret_key: str) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
        # Path-style keeps signed URLs under https://<account>.r2.cloudflarestorage.com/<bucket>/...,
        # matching the portal CSP wildcard and Cloudflare's TLS SAN.
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def _create_r2_client() -> tuple[Any, str]:
    access_key = _unwrap_secret(settings.cf_r2_access_key_id)
    secret_key = _unwrap_secret(settings.cf_r2_secret_access_key)
    endpoint = _validate_r2_endpoint(_unwrap_secret(settings.cf_r2_endpoint))
    bucket = (settings.cf_r2_portal_bucket or "").strip()

    if not access_key or not secret_key or not bucket:
        raise PortalMediaUnavailableError("Portal media storage credentials unavailable")

    return _get_cached_r2_client(endpoint, access_key, secret_key), bucket


def list_portal_video_guides(category: str | None = None) -> list[dict[str, Any]]:
    """Return client-safe guide metadata, optionally filtered by category."""
    normalized_category = category.strip().lower() if category else None
    return [
        guide.to_public_dict()
        for guide in _PORTAL_VIDEO_GUIDES
        if normalized_category is None or guide.category == normalized_category
    ]


def presign_portal_video(video_id: str, ttl_seconds: int = _DEFAULT_TTL_SECONDS) -> dict[str, Any]:
    """Generate short-lived SigV4 presigned URLs for one allowlisted portal guide."""
    normalized_id = video_id.strip().upper()
    guide = _GUIDE_BY_ID.get(normalized_id)
    if guide is None:
        raise PortalMediaNotFoundError(f"Unknown portal video guide: {normalized_id}")

    clamped_ttl = max(_MIN_TTL_SECONDS, min(_MAX_TTL_SECONDS, int(ttl_seconds)))
    client, bucket = _create_r2_client()

    video_url = client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "Key": guide.video_key,
            "ResponseContentType": "video/mp4",
        },
        ExpiresIn=clamped_ttl,
    )
    poster_url = client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "Key": guide.poster_key,
            "ResponseContentType": "image/jpeg",
        },
        ExpiresIn=clamped_ttl,
    )

    payload = guide.to_public_dict()
    payload.update(
        {
            "video_url": video_url,
            "poster_url": poster_url,
            "expires_in": clamped_ttl,
        }
    )
    return payload
