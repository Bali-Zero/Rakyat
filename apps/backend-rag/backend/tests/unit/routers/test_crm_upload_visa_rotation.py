"""Visa rotation on ``upload_document_base64`` happens only after the new row is in.

The previous "Actual Visa" is demoted to "Previous Visa" in the SAME transaction as
the INSERT of the new document, scoped to the same client, the same family member and
live rows only; its Drive file moves after the commit, best effort.  A failed upload,
a failed INSERT or a rolled-back transaction demotes nothing.
"""

from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

import pytest
from fastapi import BackgroundTasks, HTTPException

from backend.services.integrations.service_account_drive_service import (
    ServiceAccountDriveService,
)

FILE_B64 = "ZmlsZQ=="  # b"file"
NEW_ID = 900


def _row(doc_id, family=None, deleted=False, file_id=None):
    return {
        "id": doc_id,
        "client_id": 1,
        "family_member_id": family,
        "deleted_at": "t" if deleted else None,
        "subfolder": "Actual Visa",
        "is_archived": False,
        "file_id": file_id or f"old-file-{doc_id}",
    }


class _World:
    """A tiny documents table plus an ordered event log."""

    def __init__(self, docs, insert_error=None, post_error=None):
        self.docs = docs
        self.events = []
        self.insert_error = insert_error
        self.post_error = post_error
        self.snapshot = None

    def matches(self, sql, row, client_id, family_member_id, new_id):
        if row["client_id"] != client_id or row["subfolder"] != "Actual Visa":
            return False
        if row["is_archived"] or row["id"] == new_id:
            return False
        if "deleted_at IS NULL" in sql and row["deleted_at"] is not None:
            return False
        if "family_member_id IS NOT DISTINCT FROM" in sql:
            return row["family_member_id"] == family_member_id
        return True

    def subfolder_of(self, doc_id):
        return next(r["subfolder"] for r in self.docs if r["id"] == doc_id)


class _Tx:
    def __init__(self, world):
        self.world = world

    async def __aenter__(self):
        self.world.snapshot = [dict(r) for r in self.world.docs]
        self.world.events.append("begin")
        return self

    async def __aexit__(self, exc_type, *a):
        if exc_type is None:
            self.world.events.append("commit")
        else:
            self.world.docs[:] = self.world.snapshot
            self.world.events.append("rollback")
        return False


def _pool(world, family=None):
    conn = AsyncMock()
    conn.transaction = MagicMock(side_effect=lambda: _Tx(world))
    client = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": None,
        "phone_normalized": None,
    }

    async def fetchrow(sql, *args):
        if "FROM clients" in sql:
            return client
        if "'Actual Visa'" in sql and "SELECT" in sql:  # legacy unscoped pre-upload SELECT
            for r in world.docs:
                if world.matches(sql, r, args[0], None, None):
                    return {"id": r["id"], "file_id": r["file_id"]}
        return None

    async def fetchval(sql, *args):
        if "INSERT INTO documents" in sql:
            world.events.append("insert")
            if world.insert_error:
                raise world.insert_error
            new = _row(NEW_ID, family=args[11], file_id="new-file")
            new["subfolder"] = args[8]
            world.docs.append(new)
            return NEW_ID
        if "content_hash" in sql:
            return None
        if sql.lstrip().startswith("SELECT 1 FROM client_family_members"):
            return 1  # the member belongs to the client
        raise AssertionError(f"unexpected fetchval: {sql[:80]}")

    async def fetch(sql, *args):
        if "SET subfolder = 'Previous Visa'" in sql:
            out = []
            for r in world.docs:
                if world.matches(sql, r, args[0], args[1], args[2]):
                    r["subfolder"] = "Previous Visa"
                    out.append({"id": r["id"], "file_id": r["file_id"]})
            world.events.append("demote")
            return out
        raise AssertionError(f"unexpected fetch: {sql[:80]}")

    async def execute(sql, *args):
        if "SET subfolder = 'Previous Visa'" in sql:  # legacy per-row demotion
            for r in world.docs:
                if r["id"] == args[0]:
                    r["subfolder"] = "Previous Visa"
            world.events.append("demote")
        elif "SET ocr_status" in sql and world.post_error:
            raise world.post_error

    conn.fetchrow.side_effect = fetchrow
    conn.fetchval.side_effect = fetchval
    conn.fetch.side_effect = fetch
    conn.execute.side_effect = execute
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)
    return pool


def _drive(world, upload_error=None, move_error=None):
    # Autospec: a call with a signature the real service does not have raises TypeError.
    drive = create_autospec(ServiceAccountDriveService, instance=True)
    drive.get_file_metadata.return_value = {
        "id": "root",
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    async def resolve(name, parent, conn=None):
        return f"folder:{name}"

    async def upload(**kw):
        world.events.append("upload")
        if upload_error:
            raise upload_error
        return {"id": "new-file", "webViewLink": "https://d/x"}

    async def move(file_id, from_parent_id, to_parent_id):
        world.events.append("move")
        if move_error:
            raise move_error
        return {}

    drive.resolve_canonical_folder.side_effect = resolve
    drive.upload_file_to_folder.side_effect = upload
    drive.move_file.side_effect = move
    return drive


async def _upload(pool, drive, family_member_id=None):
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    with (
        patch("backend.app.core.config.settings.gdrive_individuals_folder_id", "individuals"),
        patch("backend.app.core.config.settings.gdrive_companies_folder_id", "companies"),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive,
        ),
    ):
        return await upload_document_base64(
            client_id=1,
            data=DocumentUploadBase64(
                file=FILE_B64,
                file_name="visa.pdf",
                document_type="visa",
                document_category="immigration",
                subfolder_hint="Actual Visa",
                family_member_id=family_member_id,
            ),
            pool=pool,
            current_user={"email": "staff@example.test", "role": "admin"},
            background_tasks=BackgroundTasks(),
            access_already_verified=True,
        )


@pytest.mark.asyncio
async def test_failed_drive_upload_demotes_nothing():
    world = _World([_row(10)])
    drive = _drive(world, upload_error=RuntimeError("drive down"))

    with pytest.raises(HTTPException) as exc:
        await _upload(_pool(world), drive)

    assert exc.value.status_code == 500
    assert world.subfolder_of(10) == "Actual Visa"
    assert "demote" not in world.events
    drive.move_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_insert_demotes_nothing():
    world = _World([_row(10)], insert_error=RuntimeError("insert failed"))
    drive = _drive(world)

    with pytest.raises(HTTPException):
        await _upload(_pool(world), drive)

    assert world.subfolder_of(10) == "Actual Visa"
    assert "demote" not in world.events
    drive.move_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_failure_after_demotion_rolls_it_back():
    """The demotion is inside the transaction: a later failure in it takes it back."""
    world = _World([_row(10)], post_error=RuntimeError("late failure"))
    drive = _drive(world)

    with pytest.raises(HTTPException):
        await _upload(_pool(world), drive)

    assert world.subfolder_of(10) == "Actual Visa"
    assert world.events[-1] == "rollback"
    drive.move_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_success_demotes_same_member_only_inside_the_transaction():
    world = _World(
        [
            _row(10, family=7),  # same member: demoted
            _row(11, family=8),  # another member: untouched
            _row(12, family=7, deleted=True),  # deleted row: untouched
            _row(13, family=None),  # the client's own visa: untouched
        ]
    )
    drive = _drive(world)

    result = await _upload(_pool(world), drive, family_member_id=7)

    assert result["success"] is True
    assert world.subfolder_of(10) == "Previous Visa"
    assert world.subfolder_of(11) == "Actual Visa"
    assert world.subfolder_of(12) == "Actual Visa"
    assert world.subfolder_of(13) == "Actual Visa"
    assert world.subfolder_of(NEW_ID) == "Actual Visa"
    ev = world.events
    assert ev.index("upload") < ev.index("begin") < ev.index("insert") < ev.index("demote")
    assert ev.index("demote") < ev.index("commit") < ev.index("move")
    drive.move_file.assert_awaited_once_with(
        file_id="old-file-10",
        from_parent_id="folder:Actual Visa",
        to_parent_id="folder:Previous Visa",
    )


@pytest.mark.asyncio
async def test_drive_move_failure_after_commit_keeps_db_demotion_and_succeeds():
    world = _World([_row(10)])
    drive = _drive(world, move_error=RuntimeError("move denied"))

    result = await _upload(_pool(world), drive)

    assert result["success"] is True
    assert result["document_id"] == NEW_ID
    assert world.subfolder_of(10) == "Previous Visa"
    assert world.events.index("commit") < world.events.index("move")
