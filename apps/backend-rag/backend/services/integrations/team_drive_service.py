import logging
from typing import Any

import httpx

from backend.services.integrations.drive.drive_audit import DriveAuditLogger

# Import dei sottomoduli specializzati (risultato del refactoring del God Object)
from backend.services.integrations.drive.drive_auth import DriveAuthManager
from backend.services.integrations.drive.drive_operations import DriveOperationsManager
from backend.services.integrations.drive.drive_permissions import DrivePermissionsManager

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class TeamDriveService:
    """
    Facade Pattern per Team Drive.
    Fornisce accesso a Google Drive per i membri del team delegando
    autenticazione, operazioni, permessi e audit ai rispettivi manager.

    Coordina i sottomoduli condividendo un singolo Connection Pool HTTPX
    per azzerare la latenza e prevenire memory leak.
    """

    def __init__(self, db_pool: Any) -> None:
        self.db_pool = db_pool

        # 1. Ottimizzazione HTTP: Client asincrono condiviso per reuse delle connessioni.
        limits = httpx.Limits(max_keepalive_connections=20, max_connections=100)
        # golden-rule-10-exempt: one client per TeamDriveService, closed by close(); the Team Drive router (get_drive) and the admin probe call it when their request is done
        self.http_client = httpx.AsyncClient(  # golden-rule-10-exempt
            limits=limits, timeout=30.0
        )

        # 2. Inizializzazione dei sottomoduli (Dependency Injection interna)
        self.audit = DriveAuditLogger()

        self.auth = DriveAuthManager(db_pool=self.db_pool, http_client=self.http_client)

        self.operations = DriveOperationsManager(
            auth_manager=self.auth,
            http_client=self.http_client,
            audit=self.audit,
        )

        self.permissions = DrivePermissionsManager(
            auth_manager=self.auth,
            http_client=self.http_client,
            audit=self.audit,
        )

    def is_configured(self) -> bool:
        """Check if Drive service is configured (auth manager available)."""
        return self.auth is not None

    @property
    def service_account_available(self) -> bool:
        """Return True if a service-account credential is ready for upload.

        Delegates to DriveAuthManager.  The documents mixin uses this as a
        fallback check when OAuth is unavailable (see _upload_to_drive).
        If the auth manager itself is absent, we conservatively return False.
        """
        if self.auth is None:
            return False
        # DriveAuthManager exposes service_account_available if configured
        return bool(getattr(self.auth, "service_account_available", False))

    async def close(self) -> None:
        """
        Close the httpx connection pool. Whoever builds the service closes it:
        the Team Drive router (get_drive) at the end of each request, the admin
        probe after its listing.
        """
        await self.http_client.aclose()
        logger.info("TeamDriveService HTTP client chiuso correttamente.")

    # =========================================================================
    # DELEGAZIONE METODI AUTH (Proxy/Facade)
    # =========================================================================

    async def get_access_token(self, user_id: str = "system") -> str | None:
        return await self.auth.get_access_token(user_id)

    async def get_user_allowed_folders(self, user_email: str) -> tuple[list[str], bool]:
        return await self.auth.get_user_allowed_folders(user_email)

    # =========================================================================
    # DELEGAZIONE METODI OPERATIONS (Proxy/Facade)
    # =========================================================================

    async def list_files(
        self,
        user_email: str,
        folder_id: str | None = None,
        q: str | None = None,
        page_size: int = 50,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        return await self.operations.list_files(
            user_email=user_email,
            folder_id=folder_id,
            q=q,
            page_size=page_size,
            page_token=page_token,
        )

    async def get_file_metadata(self, user_email: str, file_id: str) -> dict[str, Any]:
        return await self.operations.get_file_metadata(user_email=user_email, file_id=file_id)

    async def get_storage_stats(self, user_email: str) -> dict[str, Any]:
        return await self.operations.get_storage_stats(user_email=user_email)

    async def download_file(self, user_email: str, file_id: str) -> Any:
        return await self.operations.download_file(user_email=user_email, file_id=file_id)

    async def get_folder_path(self, user_email: str, folder_id: str) -> list[dict[str, Any]]:
        return await self.operations.get_folder_path(user_email=user_email, folder_id=folder_id)

    async def search_files(
        self,
        user_email: str,
        query: str,
        file_type: str | None = None,
        page_size: int = 20,
    ) -> list[dict[str, Any]]:
        return await self.operations.search_files(
            user_email=user_email,
            query=query,
            file_type=file_type,
            page_size=page_size,
        )

    async def upload_file(self, user_email: str, file: Any, parent_id: str) -> dict[str, Any]:
        return await self.operations.upload_file(
            user_email=user_email,
            file=file,
            parent_id=parent_id,
        )

    async def create_folder(self, user_email: str, request: Any) -> dict[str, Any]:
        return await self.operations.create_folder(user_email=user_email, request=request)

    async def create_doc(self, user_email: str, request: Any) -> dict[str, Any]:
        return await self.operations.create_doc(user_email=user_email, request=request)

    async def rename_file(self, user_email: str, file_id: str, request: Any) -> dict[str, Any]:
        return await self.operations.rename_file(
            user_email=user_email,
            file_id=file_id,
            request=request,
        )

    async def delete_file(
        self,
        user_email: str,
        file_id: str,
        permanent: bool = False,
    ) -> dict[str, Any]:
        return await self.operations.delete_file(
            user_email=user_email,
            file_id=file_id,
            permanent=permanent,
        )

    async def move_file(
        self,
        user_email: str,
        file_id: str,
        new_parent_id: str,
        old_parent_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.operations.move_file(
            user_email=user_email,
            file_id=file_id,
            new_parent_id=new_parent_id,
            old_parent_id=old_parent_id,
        )

    async def copy_file(
        self,
        user_email: str,
        file_id: str,
        new_name: str | None = None,
        parent_folder_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.operations.copy_file(
            user_email=user_email,
            file_id=file_id,
            new_name=new_name,
            parent_folder_id=parent_folder_id,
        )

    # =========================================================================
    # DELEGAZIONE METODI PERMISSIONS (Proxy/Facade)
    # =========================================================================

    async def list_permissions(self, user_email: str, file_id: str) -> list[dict[str, Any]]:
        return await self.permissions.list_permissions(user_email=user_email, file_id=file_id)

    async def add_permission(self, user_email: str, file_id: str, request: Any) -> dict[str, Any]:
        return await self.permissions.add_permission(
            user_email=user_email,
            file_id=file_id,
            request=request,
        )

    async def update_permission(
        self,
        user_email: str,
        file_id: str,
        permission_id: str,
        request: Any,
    ) -> dict[str, Any]:
        return await self.permissions.update_permission(
            user_email=user_email,
            file_id=file_id,
            permission_id=permission_id,
            request=request,
        )

    async def remove_permission(
        self,
        user_email: str,
        file_id: str,
        permission_id: str,
    ) -> dict[str, Any]:
        return await self.permissions.remove_permission(
            user_email=user_email,
            file_id=file_id,
            permission_id=permission_id,
        )


def get_team_drive_service(db_pool: Any = None) -> TeamDriveService:
    """Helper compatibile con le vecchie dependencies FastAPI"""
    return TeamDriveService(db_pool)
