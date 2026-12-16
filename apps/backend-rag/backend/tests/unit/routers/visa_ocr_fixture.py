"""A leased, synthetic document. The reader, settlement and client SQL run for real."""

from contextlib import contextmanager
from unittest.mock import AsyncMock, patch

from backend.services.documents import visa_ocr_jobs as jobs


@contextmanager
def visa_read(pool, fields, *, passport="AB123456", mime="image/jpeg"):
    conn = pool._mock_conn
    doc = {
        "id": 5,
        "client_id": 42,
        "file_id": "synthetic-file",
        "document_type": "visa",
        "content_hash": None,
        "family_member_id": None,
        "ocr_extracted_data": None,
        "ocr_status": "pending",
        "needed": True,
        "snapshot": b"same",
        "issue_date": None,
        "expiry_date": None,
    }
    job = dict(doc, attempts=0, token="lease", manual=True)
    conn.fetchrow = AsyncMock(
        side_effect=[doc, {"passport_number": passport, "date_of_birth": None}]
    )
    conn.fetchval = AsyncMock(return_value="lease")
    conn.fetch = AsyncMock(
        return_value=[
            {"code": "D12", "name": "Pre-Investment"},
            {"code": "E28A", "name": "Investor KITAS"},
        ]
    )
    drive = AsyncMock()
    drive.get_file_metadata.return_value = {
        "id": "synthetic-file",
        "trashed": False,
        "size": 5,
        "mimeType": mime,
    }
    drive.download_file_content.return_value = b"bytes"
    reader = AsyncMock(
        **(
            {"side_effect": fields}
            if isinstance(fields, Exception)
            else {"return_value": {**fields, "holder_corroborated": True}}
        )
    )
    with (
        patch.object(jobs, "claim", AsyncMock(return_value=job)),
        patch.object(jobs, "ServiceAccountDriveService", lambda: drive),
        patch.object(jobs, "read_document", reader),
        patch.object(jobs, "invalidate_cache", AsyncMock()),
    ):
        yield reader
