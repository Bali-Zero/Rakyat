"""
Document Retrieval Service
Responsibility: PDF download and document handling from Google Drive
"""

import io
import logging
import os

from googleapiclient.http import MediaIoBaseDownload

from backend.services.integrations.google_drive_service import GoogleDriveService
from backend.services.oracle.oracle_google_services import google_services

logger = logging.getLogger(__name__)


class DocumentRetrievalService:
    """
    Service for document retrieval from Google Drive.

    Responsibility: Download PDFs from Google Drive using fuzzy search.
    """

    def download_pdf_from_drive(self, filename: str) -> str | None:
        """
        Download PDF from Google Drive using fuzzy search.

        Args:
            filename: PDF filename to search for

        Returns:
            Temporary file path if found, None otherwise
        """
        if not google_services.drive_service:
            logger.warning("⚠️ Google Drive service not available")
            return None

        try:
            clean_name = os.path.splitext(os.path.basename(filename))[0]
            logger.info("🔍 Searching for document: %s", clean_name)

            # Each name is escaped before it goes between quotes in the Drive
            # search string: a quote in a file name cannot end that string.
            names = [
                clean_name,
                clean_name.replace("_", " "),
                clean_name.replace("-", " "),
                clean_name.replace("_", ""),
            ]
            search_queries = [
                f"name contains '{GoogleDriveService._sanitize_drive_query_string(name)}'"
                " and mimeType = 'application/pdf' and trashed = false"
                for name in names
            ]

            for query in search_queries:
                results = (
                    google_services.drive_service.files()
                    .list(q=query, fields="files(id, name, size, createdTime)", pageSize=1)
                    .execute()
                )

                files = results.get("files", [])
                if files:
                    found_file = files[0]
                    logger.info(f"✅ Found match: '{found_file['name']}' (ID: {found_file['id']})")

                    request = google_services.drive_service.files().get_media(
                        fileId=found_file["id"],
                    )
                    file_stream = io.BytesIO()
                    downloader = MediaIoBaseDownload(file_stream, request)

                    done = False
                    while done is False:
                        _status, done = downloader.next_chunk()

                    file_stream.seek(0)
                    # The Drive file's own name, never the path it may spell:
                    # a name such as "../x.pdf" cannot write outside /tmp.
                    safe_name = os.path.basename(found_file["name"])
                    if safe_name in ("", ".", ".."):
                        safe_name = "document.pdf"
                    temp_path = f"/tmp/{safe_name}"

                    with open(temp_path, "wb") as temp_file:
                        temp_file.write(file_stream.read())

                    return temp_path

            return None

        except Exception as e:
            logger.error("❌ Error downloading from Drive: %s", e)
            return None
