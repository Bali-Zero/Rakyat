"""Synthetic tax company pilot payload shared by the pilot map tests (no real client data)."""

import copy
from typing import Any

PILOT_KEY = "example"
COMPANY_NAME = "Example Trading PT"
TAX_MEMBER_NAME = "Tax Owner One"
PERSON_A = "Person Alpha"
PERSON_B = "Person Beta"

_SYNTHETIC_PAYLOAD: dict[str, Any] = {
    "key": PILOT_KEY,
    "company": {"name": COMPANY_NAME, "aliases": ["EXAMPLE"]},
    "tax_member": {
        "name": TAX_MEMBER_NAME,
        "workspace_branch": "Tax / Example",
        "source_folder_url": "https://drive.google.com/drive/folders/folder-tax-owner",
    },
    "drive_folders": {
        "operational": "https://drive.google.com/drive/folders/folder-operational",
        "tax": "https://drive.google.com/drive/folders/folder-tax",
    },
    "persons": [
        {
            "name": PERSON_A,
            "folder_url": "https://drive.google.com/drive/folders/folder-alpha",
            "evidence": ["Passport", "Company deed"],
            "role": "Director",
            "role_confidence": "high",
            "relationship_confidence": "confirmed",
        },
        {
            "name": PERSON_B,
            "folder_url": None,
            "evidence": ["Visa"],
            "role": None,
            "role_confidence": "unconfirmed",
            "relationship_confidence": "unconfirmed",
        },
    ],
    "documents": [
        {
            "name": "SPT sample",
            "group": "tax",
            "evidence_url": "https://drive.google.com/file/d/file-spt/view",
            "sensitivity": "financial",
            "confidence": "confirmed",
        },
        {
            "name": "Company profile",
            "group": "company",
            "evidence_url": "https://drive.google.com/file/d/file-profile/view",
            "sensitivity": "company",
            "confidence": "confirmed",
        },
    ],
    "duplicate_candidates": [
        {
            "label": "Two similar folders",
            "urls": [
                "https://drive.google.com/drive/folders/folder-operational",
                "https://drive.google.com/drive/folders/folder-tax",
            ],
            "confidence": "medium",
        }
    ],
    "gaps": [{"code": "confirm_company_roles", "label": "Confirm company roles", "severity": "high"}],
    "evidence_links": [
        {
            "label": "Operational folder",
            "url": "https://drive.google.com/drive/folders/folder-operational",
            "kind": "folder",
        }
    ],
    "ai_recap": ["Synthetic recap for tests."],
}


def synthetic_payload() -> dict[str, Any]:
    """A fresh copy of the stored shape: no derived fields, they are built on validation."""
    return copy.deepcopy(_SYNTHETIC_PAYLOAD)
