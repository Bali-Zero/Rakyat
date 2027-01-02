"""
Team Drive API Router

Provides Google Drive file access for authenticated team members.
Uses Service Account authentication - no individual OAuth needed.

Team members with Zoho email can access shared Drive files through Zantara.
Files are filtered based on user's department:
- Setup Team: Legal, Immigration, Visa folders
- Tax Department: Tax, Finance folders
- Marketing: Marketing, Content folders
- Board: All folders
"""

import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.auth import require_team_member
from backend.app.utils.crm_utils import is_super_admin
from backend.core.cache import invalidate_cache
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.integrations.team_drive_service import (
    TeamDriveService,
    get_team_drive_service,
)

logger = logging.getLogger(__name__)

# Every route here acts through the Service Account (full `drive` scope), so
# authentication alone is not enough: a client-portal or partner JWT used to
# reach the whole router. Only people on the team may use it.
router = APIRouter(
    prefix="/api/drive",
    tags=["Team Drive"],
    dependencies=[Depends(require_team_member)],
)

# Shared folders visible to everyone
# Includes department folders from AMBARADAM Shared Drive
SHARED_FOLDERS = [
    "_Shared",
    "Shared",
    "Common",
    "Templates",
    # Department folders (AMBARADAM Shared Drive)
    "BOARD",
    "CRM",
    "MARKETING",
    "TAX DEPARTMENT",
    "PERATURAN",
]


class FileItem(BaseModel):
    """File or folder item."""

    id: str
    name: str
    type: str  # 'file' or 'folder'
    mimeType: str
    size: int = 0
    modifiedTime: str | None = None
    webViewLink: str | None = None
    thumbnailLink: str | None = None


class FileListResponse(BaseModel):
    """Response for file listing."""

    files: list[FileItem]
    next_page_token: str | None = None


class MoveRequest(BaseModel):
    """Request to move a file/folder."""

    new_parent_id: str
    old_parent_id: str | None = None


class CopyRequest(BaseModel):
    """Request to copy a file."""

    new_name: str | None = None
    parent_id: str | None = None


class OperationResponse(BaseModel):
    """Response for file operations."""

    success: bool
    file: FileItem | None = None
    message: str | None = None


# Dependency to get drive service (with OAuth support)
async def get_drive(
    pool: Annotated[any, Depends(get_database_pool)],
) -> AsyncIterator[TeamDriveService]:
    """
    Get TeamDriveService with OAuth support.

    Uses db_pool to lookup OAuth SYSTEM token for 30TB quota.
    Falls back to Service Account if OAuth not configured.

    Each request builds its own service, and with it its own httpx client and
    connection pool: the client is closed once the request is done, whatever
    its outcome.
    """
    service = get_team_drive_service(db_pool=pool)
    try:
        if not service.is_configured():
            raise HTTPException(status_code=503, detail="Google Drive integration not configured")
        yield service
    finally:
        await service.close()


_FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"


async def get_user_allowed_folders(
    user_email: str,
    pool,
    context_folder: str | None = None,
    strict: bool = False,
) -> tuple[list[str], bool]:
    """
    Get list of folder names the user is allowed to access.
    Uses folder_access_rules table for granular permissions.

    Args:
        user_email: User's email address
        pool: Database connection pool
        context_folder: Parent folder name (None = root level)
        strict: raise instead of answering the shared-folders fallback: 403 for a
            user who is not active staff, 503 when the rules cannot be read. The
            listing keeps the fallback; an authorization decision must not.

    Returns (folder_names, can_see_all)
    - folder_names: List of allowed folder patterns
    - can_see_all: Always False now (granular permissions for everyone)
    """
    try:
        async with pool.acquire() as conn:
            # Get user's department and role
            user_row = await conn.fetchrow(
                """
                SELECT tm.department, tm.full_name, d.name as role_name, d.can_see_all
                FROM team_members tm
                LEFT JOIN departments d ON tm.department = d.code
                WHERE tm.email = $1 AND tm.active = true
                  -- Real-staff guard (fail-closed): client-portal rows
                  -- (role='client', NULL/blank role = not proven staff) must
                  -- not match as drive identity — they fall to the not-found
                  -- default below. Mirrors whatsapp_identity.py.
                  AND NULLIF(BTRIM(LOWER(COALESCE(tm.role, ''))), '') IS NOT NULL
                  AND LOWER(BTRIM(COALESCE(tm.role, ''))) <> 'client'
                """,
                user_email,
            )

            if not user_row:
                # User not found, return only default shared folders
                if strict:
                    raise HTTPException(status_code=403, detail="Team member not found")
                return SHARED_FOLDERS.copy(), False

            department = user_row["department"]
            full_name = user_row["full_name"] or ""
            can_see_all = user_row["can_see_all"] or False

            # Determine user's role from can_see_all flag
            # Board members have can_see_all=True in their department
            role = "board" if can_see_all else "team"

            # Query folder_access_rules with priority order
            # Priority: user_email > department_code > role > default (*)
            # context_folder = NULL in DB means "applies everywhere" (wildcard context)
            rules = await conn.fetch(
                """
                SELECT allowed_folders, priority
                FROM folder_access_rules
                WHERE active = true
                  AND (
                    context_folder IS NULL  -- NULL = applies everywhere
                    OR context_folder = $3  -- specific context match
                  )
                  AND (
                    user_email = $1
                    OR department_code = $2
                    OR role = $4
                    OR role = '*'
                  )
                ORDER BY priority DESC
                """,
                user_email,
                department,
                context_folder,
                role,
            )

            # Aggregate all allowed folders
            allowed = set()
            has_wildcard = False
            for rule in rules:
                folders = rule["allowed_folders"]
                if folders:
                    # Check for wildcard - user sees EVERYTHING
                    if "*" in folders:
                        has_wildcard = True
                        logger.info("[TEAM_DRIVE] Wildcard access for %s", redact_identifier_for_log(user_email))
                        break
                    allowed.update(folders)

            # If wildcard found, return can_see_all=True
            if has_wildcard:
                return ["*"], True

            # Always add user's personal folder (first name)
            if full_name:
                first_name = full_name.split()[0]
                allowed.add(first_name)
                allowed.add(full_name)

            # Always include shared folders (department folders visible to everyone)
            allowed.update(SHARED_FOLDERS)

            logger.info(
                f"[TEAM_DRIVE] Permissions for {redact_identifier_for_log(user_email)} in context={context_folder}: {list(allowed)}",
            )

            return list(allowed), False

    except HTTPException:
        raise
    except Exception as e:
        logger.error("[TEAM_DRIVE] Error getting user folders: %s", e)
        if strict:
            raise HTTPException(
                status_code=503, detail="Folder permissions are temporarily unavailable"
            ) from e
        # On error, return only shared folders
        return SHARED_FOLDERS.copy(), False


def folder_matches_allowed(folder_name: str, allowed_folders: list[str]) -> bool:
    """
    Check if a folder name matches any of the allowed folder patterns.

    Uses whole-word matching to avoid false positives like:
    - "Tax" matching "Taxation"
    - "Legal" matching "Illegal"
    """
    # Wildcard means full access
    if "*" in allowed_folders:
        return True

    folder_lower = folder_name.lower()

    for allowed in allowed_folders:
        allowed_lower = allowed.lower()

        # 1. Exact match (case-insensitive)
        if folder_lower == allowed_lower:
            return True

        # 2. Word boundary match - folder name starts with allowed pattern
        # e.g., "Legal Documents" matches "Legal" but "Illegal" does not
        if folder_lower.startswith(allowed_lower + " ") or folder_lower.startswith(
            allowed_lower + "_",
        ):
            return True

        # 3. Word boundary match - allowed pattern is a complete word in folder name
        # e.g., "Client Tax Files" matches "Tax" but "Taxation Info" does not
        import re

        pattern = r"\b" + re.escape(allowed_lower) + r"\b"
        if re.search(pattern, folder_lower):
            return True

    return False


@router.get("/status")
async def drive_status(
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
) -> dict[str, Any]:
    """
    Check if Drive integration is configured and accessible.

    Uses Service Account — no OAuth required.
    Returns connected=true whenever the SA credentials are configured,
    even if the generic list_files() call fails (SA may only have access
    to the BZ root folder, not the implicit root).
    """
    # This router is Service-Account-only (no per-user OAuth flow) — see
    # module docstring. TeamDriveService has no get_connection_info(); the
    # mode/OAuth signal is computed here from the real facade API.
    is_oauth = False
    conn_info = {
        "mode": "service_account" if drive.service_account_available else "not_configured",
        "connected_as": "service_account",
        "is_oauth": is_oauth,
    }

    root_folder_id = (settings.team_drive_root_folder_id or "").strip() or None

    try:
        # Quick test - list 1 file (may fail if SA has no access to implicit root)
        result = await drive.list_files(user_email="system", page_size=1)
        files_accessible = len(result.get("files", [])) > 0
    except Exception as e:
        logger.warning("[TEAM_DRIVE] Generic list_files failed, trying BZ root folder: %s", e)
        files_accessible = False
        if root_folder_id is None:
            logger.warning("[TEAM_DRIVE] TEAM_DRIVE_ROOT_FOLDER_ID unset, root folder probe skipped")
        else:
            try:
                result = await drive.list_files(
                    user_email="system", folder_id=root_folder_id, page_size=1
                )
                files_accessible = len(result.get("files", [])) > 0
                logger.info("[TEAM_DRIVE] BZ root folder accessible: %s", files_accessible)
            except Exception as e2:
                logger.error(
                    "[TEAM_DRIVE] BZ root folder also failed: %s. Returning connected=true anyway (SA is configured).",
                    e2,
                )

    return {
        "status": "connected",
        "mode": conn_info.get("mode", "service_account"),
        "connected_as": conn_info.get("connected_as", "service_account"),
        "is_oauth": conn_info.get("is_oauth", False),
        "files_accessible": files_accessible,
        "root_folder_id": root_folder_id,
        "quota_info": "30TB"
        if conn_info.get("is_oauth", False)
        else settings.team_drive_quota_label,
    }


@router.get("/stats")
async def drive_stats(
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
) -> dict[str, Any]:
    """
    Aggregate storage statistics for the team Drive: total storage used,
    files count, folders count, storage by type, largest files.

    Backs the `get_drive_storage_stats` MCP tool, whose call to this exact
    path (`/api/drive/stats`) predates this route's existence — every call
    404'd silently (suppressed by error_monitoring.py's Drive 404 filter)
    until this handler was added.
    """
    return await drive.get_storage_stats(user_email="system")


@router.get("/files", response_model=FileListResponse)
async def list_files(
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[any, Depends(get_database_pool)],
    folder_id: str | None = Query(None, description="Folder ID to list contents of"),
    page_size: int = Query(50, ge=1, le=100),
    page_token: str | None = Query(None, description="Pagination token"),
    q: str | None = Query(None, description="Search query"),
) -> FileListResponse:
    """
    List the files of a folder, or the files a search query matches.
    For a caller who is not an admin, the folders in the answer are filtered
    by the caller's folder_access_rules, those that name no context_folder;
    files are returned as Drive lists them.

    - If `folder_id` is provided, lists contents of that folder
    - If `q` is provided, it is passed to Drive as a search expression; a
      listing that carries `q` is not widened to Shared Drives
    - `folder_id` and `q` together are refused (400)
    - Otherwise, lists what Drive answers with no folder and no query: a page
      of the items that are not trashed, not only the root; this listing is
      not widened to Shared Drives either
    """
    if folder_id and q:
        # A listing that carries `q` is never widened to Shared Drives
        # (DriveOperationsManager.list_files), so for a folder that lives in
        # one it would answer "no files". Said here, outside the catch-all
        # below, which would turn it into a 500.
        raise HTTPException(
            status_code=400,
            detail="q cannot be combined with folder_id: search by name at /api/drive/search",
        )
    try:
        user_email = current_user.get("email", "")

        # Admin API keys bypass folder permission filtering
        user_role = current_user.get("role", "")
        is_admin = user_role == "admin"

        result = await drive.list_files(
            user_email=user_email,
            folder_id=folder_id,
            page_size=page_size,
            page_token=page_token,
            q=q,
        )

        files = result["files"]

        if not is_admin:
            # The rules that name a context_folder are not applied. The name of
            # the listed folder used to be read through
            # TeamDriveService.get_folder_path, which DriveOperationsManager
            # never had: the lookup failed on every call and the filter fell
            # back to the rules that name no context. That fallback is what
            # this states. Applying the context rules would widen what a team
            # member sees inside a folder, which is not done here.
            allowed_folders, _ = await get_user_allowed_folders(user_email, pool)

            # Apply folder filtering (at ALL levels, not just root)
            filtered_files = []
            for f in files:
                if f["type"] != "folder" or folder_matches_allowed(f["name"], allowed_folders):
                    filtered_files.append(f)

            if len(filtered_files) != len(files):
                logger.info(
                    "[TEAM_DRIVE] Filtered %d -> %d items for a caller who is not an admin",
                    len(files),
                    len(filtered_files),
                )

            files = filtered_files

        return FileListResponse(
            files=[FileItem(**f) for f in files],
            next_page_token=result.get("next_page_token"),
        )

    except Exception as e:
        error_msg = str(e).lower()
        if "not found" in error_msg or "404" in error_msg:
            logger.warning("[TEAM_DRIVE] Resource not found: %s", e)
            raise HTTPException(status_code=404, detail="Folder not found") from e
        logger.error("[TEAM_DRIVE] Error listing files: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/files/{file_id}")
async def get_file(
    file_id: str,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[Any, Depends(get_database_pool)],
) -> FileItem:
    """
    Get metadata for a specific file.

    An item of a Shared Drive is answered only to a caller for whom
    require_shared_drive_folder_access passes: every folder on the chain below
    the Shared Drive root must pass the listing's folder_matches_allowed,
    top-down (exempt: admin role, wildcard rule, Board). That docstring is the
    single source of the contract; 403 otherwise.
    """
    user_email = current_user.get("email", "")
    shared_drive = await require_shared_drive_folder_access(drive, current_user, pool, file_id)
    try:
        file = await drive.get_file_metadata(user_email, file_id, shared_drive=shared_drive)
        return FileItem(**file)

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error getting file %s: %s", file_id, e)
        raise HTTPException(status_code=404, detail="File not found") from e


@router.get("/search")
async def search_files(
    q: str,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    file_type: str | None = Query(
        None,
        description="Filter by type: folder, document, spreadsheet, pdf",
    ),
    page_size: int = Query(20, ge=1, le=50),
) -> dict[str, Any]:
    """
    Search for files by name.
    """
    try:
        user_email = current_user.get("email", "")
        files = await drive.search_files(
            user_email=user_email,
            query=q,
            file_type=file_type,
            page_size=page_size,
        )

        return {
            "query": q,
            "results": [FileItem(**f) for f in files],
            "count": len(files),
        }

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error searching: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


# =========================================================================
# CRUD Operations
# =========================================================================


async def check_write_permission(user_email: str, pool) -> bool:
    """
    Whether the caller may put a file into a folder (the destination of a
    move, the parent_id of a copy): only a caller whose folder_access_rules
    grant the wildcard "*".

    The rule this used to state, "can see the folder or one of its parents",
    read the folder's path through TeamDriveService.get_folder_path, which
    DriveOperationsManager never had: the lookup raised on every call and the
    check answered no to everyone without the wildcard. That answer is now the
    rule as written. Widening it needs more than the path: move and copy check
    only the destination, so a caller allowed to write a folder could bring
    into it a file from a folder they cannot see.
    """
    _, can_see_all = await get_user_allowed_folders(user_email, pool)
    return can_see_all


@router.delete("/files/{file_id}")
async def delete_file(
    file_id: str,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[Any, Depends(get_database_pool)],
    permanent: bool = Query(False, description="Permanently delete instead of trashing"),
) -> dict[str, Any]:
    """
    Delete a file or folder (move to trash by default).

    Permanent deletion cannot be undone, so it is Board only. Trashing an item
    of a Shared Drive, where client folders live, is Board only too (403 for
    anyone else); a member may still trash a My Drive item (#8767).
    """
    user_email = current_user.get("email", "")
    if permanent:
        await require_board(current_user, pool)
        board = True
    else:
        board = await is_board_caller(current_user, pool)
        if not board:
            await refuse_shared_drive_trash(drive, user_email, file_id)

    try:
        await drive.delete_file(
            user_email=user_email,
            file_id=file_id,
            permanent=permanent,
            shared_drive=board,
        )

        action = "eliminato definitivamente" if permanent else "spostato nel cestino"
        logger.info(
            "[TEAM_DRIVE] %s deleted %s (permanent=%s)",
            redact_identifier_for_log(user_email),
            file_id,
            permanent,
        )
        await invalidate_cache("zantara:team_drive:*")

        return {"success": True, "message": f"File {action}"}

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error deleting file: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.patch("/files/{file_id}/move", response_model=OperationResponse)
async def move_file(
    file_id: str,
    request: MoveRequest,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[Any, Depends(get_database_pool)],
) -> OperationResponse:
    """
    Move a file to a different folder.
    """
    user_email = current_user.get("email", "")

    # Check write permission on destination
    if not await check_write_permission(user_email, pool):
        raise HTTPException(
            status_code=403,
            detail="Non hai i permessi per spostare file in questa cartella",
        )

    try:
        result = await drive.move_file(
            user_email=user_email,
            file_id=file_id,
            new_parent_id=request.new_parent_id,
            old_parent_id=request.old_parent_id,
        )

        logger.info(
            f"[TEAM_DRIVE] {redact_identifier_for_log(user_email)} moved {file_id} to {request.new_parent_id}"
        )
        await invalidate_cache("zantara:team_drive:*")

        return OperationResponse(success=True, file=FileItem(**result), message="File spostato")

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error moving file: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/files/{file_id}/copy", response_model=OperationResponse)
async def copy_file(
    file_id: str,
    request: CopyRequest,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[Any, Depends(get_database_pool)],
) -> OperationResponse:
    """
    Copy a file. A source on a Shared Drive is gated as GET /files/{id} is: every
    folder on its chain below the Shared Drive root must pass the listing's
    folder_matches_allowed, top-down (exempt: admin role, wildcard rule, Board);
    see require_shared_drive_folder_access, the single source of that contract.
    """
    user_email = current_user.get("email", "")
    shared_drive = await require_shared_drive_folder_access(drive, current_user, pool, file_id)

    # Check write permission on destination if specified
    if request.parent_id:
        if not await check_write_permission(user_email, pool):
            raise HTTPException(
                status_code=403,
                detail="Non hai i permessi per copiare file in questa cartella",
            )

    try:
        result = await drive.copy_file(
            user_email=user_email,
            file_id=file_id,
            new_name=request.new_name,
            parent_folder_id=request.parent_id,
            shared_drive=shared_drive,
        )

        logger.info("[TEAM_DRIVE] %s copied %s", redact_identifier_for_log(user_email), file_id)
        await invalidate_cache("zantara:team_drive:*")

        return OperationResponse(success=True, file=FileItem(**result), message="File copiato")

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error copying file: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


# =========================================================================
# Permission Management (Board only)
# =========================================================================


class PermissionItem(BaseModel):
    """Permission entry."""

    id: str
    email: str
    name: str
    role: str  # owner, writer, commenter, reader
    type: str  # user, group, domain, anyone


class AddPermissionRequest(BaseModel):
    """Request to add permission."""

    email: str
    role: str = "reader"  # reader, commenter, writer
    send_notification: bool = True


class UpdatePermissionRequest(BaseModel):
    """Request to update permission."""

    role: str  # reader, commenter, writer


async def check_is_board(user_email: str, pool) -> bool:
    """Check if user is a board member (can_see_all)."""
    try:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT d.can_see_all
                FROM team_members tm
                JOIN departments d ON tm.department = d.code
                WHERE tm.email = $1 AND tm.active = true
                """,
                user_email,
            )
            return row and row["can_see_all"]
    except Exception:
        return False


async def is_board_caller(current_user: dict, pool) -> bool:
    """A super admin or a Board member: the predicate of the permanent DELETE."""
    if is_super_admin(current_user):
        return True
    return bool(await check_is_board(current_user.get("email", ""), pool))


async def require_board(current_user: dict, pool) -> None:
    """403 unless the caller is a super admin or a Board member."""
    if await is_board_caller(current_user, pool):
        return
    raise HTTPException(status_code=403, detail="Board access required")


# Ancestors read from Drive (the Shared Drive root included) to place an item: bounds the
# Drive calls per request at 1 + MAX_PARENT_WALK.
MAX_PARENT_WALK = 12


async def _scope_or_403(drive: TeamDriveService, user_email: str, item_id: str) -> dict:
    """Where Drive says an item lives; 403 (fail closed) when it cannot be read."""
    try:
        return await drive.get_item_scope(user_email=user_email, file_id=item_id)
    except Exception as e:
        logger.warning("[TEAM_DRIVE] Cannot resolve the location of %s: %s", item_id, e)
        raise HTTPException(
            status_code=403, detail="Cannot verify the folder of this item: access refused"
        ) from e


def _is_drive_root(node: dict) -> bool:
    """The Shared Drive's own root folder: its id is the driveId and it has no parent."""
    return bool(node.get("driveId")) and node.get("id") == node.get("driveId")


async def refuse_shared_drive_trash(drive: TeamDriveService, user_email: str, file_id: str) -> None:
    """403 when the item is on a Shared Drive or its place cannot be read (not Board)."""
    item = await _scope_or_403(drive, user_email, file_id)
    if item.get("driveId"):
        raise HTTPException(
            status_code=403, detail="Board access required to trash an item of a Shared Drive"
        )


async def require_shared_drive_folder_access(
    drive: TeamDriveService, current_user: dict, pool, file_id: str
) -> bool:
    """Gate a read or a copy by id; True when the item is to be reached as a Shared Drive item.

    A caller who is not exempt may reach an item only if the listing (list_files)
    would show them the path to it. The listing hides a folder whose name does
    not match get_user_allowed_folders (rules that name no context_folder, so no
    context rule is applied) and returns files as Drive lists them, at every
    level: so every folder on the chain below the Shared Drive root, the item
    itself included when it is a folder, must pass folder_matches_allowed. An item
    whose metadata lacks a mimeType cannot be told from a folder: 403. The
    decision is top-down, an inner name never overrides an enclosing folder.
    The chain is read from Drive, never from the client, in at most
    MAX_PARENT_WALK hops; deeper, unreadable or incomplete is 403. Whether the
    rules are too wide is not decided here (ledger row 2026-12-05).

    Exempt, as one predicate for the router: the admin role, a wildcard rule
    (exactly the listing's bypass) and the Board (is_board_caller: the callers
    who may trash or permanently delete the item). Exempt callers are not
    looked up in Drive and reach Shared Drive items, as before.

    The rules are read strictly: an unknown user is 403 and a database error is
    503, never the shared-folders fallback the listing uses. A My Drive item is
    left as it was and returns False, so the Drive call carries no
    supportsAllDrives and Drive itself refuses a Shared Drive item that came
    back without driveId.
    """
    if current_user.get("role", "") == "admin":
        return True
    if await is_board_caller(current_user, pool):
        return True
    user_email = current_user.get("email", "")
    allowed, can_see_all = await get_user_allowed_folders(user_email, pool, strict=True)
    if can_see_all or "*" in allowed:
        return True
    item = await _scope_or_403(drive, user_email, file_id)
    if not item.get("driveId"):
        return False
    chain: list[str] = []
    node = item
    if not _is_drive_root(node):
        # A missing or empty mimeType is unknown, not a file: fail closed rather than skip
        # the item's own folder name. Ancestors are folders by construction (they are
        # parents) and always join the chain, whatever their mimeType.
        if not node.get("mimeType"):
            raise HTTPException(
                status_code=403, detail="Cannot verify the folder of this item: access refused"
            )
        if node.get("mimeType") == _FOLDER_MIME_TYPE:
            chain.append(node.get("name") or "")
    hops = 0
    while not _is_drive_root(node):
        parents = node.get("parents") or []
        if not parents or hops >= MAX_PARENT_WALK:
            raise HTTPException(
                status_code=403, detail="Cannot verify the folder of this item: access refused"
            )
        node = await _scope_or_403(drive, user_email, parents[0])
        hops += 1
        if not _is_drive_root(node):
            chain.append(node.get("name") or "")
    if all(folder_matches_allowed(name, allowed) for name in chain):
        return True
    raise HTTPException(
        status_code=403,
        detail="This item is in a Shared Drive folder you are not allowed to access",
    )


@router.get("/files/{file_id}/permissions", response_model=list[PermissionItem])
async def list_permissions(
    file_id: str,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
) -> list[Any]:
    """
    List permissions for a file/folder.
    All authenticated users can view who has access.
    Zero is hidden from other users (invisible admin).
    """
    user_email = current_user.get("email", "")

    try:
        permissions = await drive.list_permissions(user_email, file_id)

        # Filter out hidden admins unless the requester is one of them
        if not is_super_admin(current_user):
            from backend.app.core.config import settings

            hidden = settings.admin_emails_set
            permissions = [p for p in permissions if (p.get("email") or "").lower() not in hidden]

        return [PermissionItem(**p) for p in permissions]

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error listing permissions: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/files/{file_id}/permissions", response_model=PermissionItem)
async def add_permission(
    file_id: str,
    request: AddPermissionRequest,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[Any, Depends(get_database_pool)],
) -> PermissionItem:
    """
    Add permission for a user. Board only: sharing runs as the Service Account,
    so it can grant any address access to any file the account can reach.
    """
    await require_board(current_user, pool)
    user_email = current_user.get("email", "")

    try:
        permission = await drive.add_permission(
            user_email=user_email,
            file_id=file_id,
            request=request,
        )

        logger.info(
            f"[TEAM_DRIVE] {redact_identifier_for_log(user_email)} added {request.role} for {redact_identifier_for_log(request.email)} on {file_id}",
        )
        await invalidate_cache("zantara:team_drive:*")

        return PermissionItem(**permission)

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error adding permission on %s: %s", file_id, type(e).__name__)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.patch("/files/{file_id}/permissions/{permission_id}", response_model=PermissionItem)
async def update_permission(
    file_id: str,
    permission_id: str,
    request: UpdatePermissionRequest,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[Any, Depends(get_database_pool)],
) -> PermissionItem:
    """
    Update permission role. Board only.
    """
    await require_board(current_user, pool)
    user_email = current_user.get("email", "")

    try:
        permission = await drive.update_permission(
            user_email=user_email,
            file_id=file_id,
            permission_id=permission_id,
            request=request,
        )

        logger.info(
            f"[TEAM_DRIVE] {redact_identifier_for_log(user_email)} updated permission {permission_id} to {request.role}",
        )
        await invalidate_cache("zantara:team_drive:*")

        return PermissionItem(**permission)

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error updating permission on %s: %s", file_id, type(e).__name__)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.delete("/files/{file_id}/permissions/{permission_id}")
async def remove_permission(
    file_id: str,
    permission_id: str,
    current_user: Annotated[dict, Depends(get_current_user)],
    drive: Annotated[TeamDriveService, Depends(get_drive)],
    pool: Annotated[Any, Depends(get_database_pool)],
) -> dict[str, Any]:
    """
    Remove permission. Board only.
    """
    await require_board(current_user, pool)
    user_email = current_user.get("email", "")

    try:
        await drive.remove_permission(
            user_email=user_email,
            file_id=file_id,
            permission_id=permission_id,
        )

        logger.info(
            "[TEAM_DRIVE] %s removed permission %s from %s",
            redact_identifier_for_log(user_email),
            permission_id,
            file_id,
        )
        await invalidate_cache("zantara:team_drive:*")

        return {"success": True, "message": "Permesso rimosso"}

    except Exception as e:
        logger.error("[TEAM_DRIVE] Error removing permission on %s: %s", file_id, type(e).__name__)
        raise HTTPException(status_code=500, detail=str(e)) from e
