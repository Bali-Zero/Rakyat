"""Staff-reviewed supporting documents. Linking a permit never delivers a process."""

from fastapi import HTTPException

ACTIVE = """d.deleted_at IS NULL AND NOT COALESCE(d.is_archived,false)
            AND COALESCE(d.status,'') NOT IN ('deleted','rejected')
            AND d.family_member_id IS NULL AND d.document_category='immigration'
            AND c.client_type='individual'"""


async def available(conn) -> bool:
    # The new application can serve traffic before its release migration finishes.
    return bool(
        await conn.fetchval("SELECT to_regclass('practice_beneficiary_documents') IS NOT NULL")
    )


async def personal_documents(conn, practice_id: int) -> list[dict]:
    rows = await conn.fetch(
        f"""SELECT d.id AS document_id,d.client_id,c.full_name AS client_name,
                   d.file_name AS document_name,d.file_id
            FROM practice_beneficiary_documents b
            JOIN documents d ON (d.id,d.client_id,d.file_id)=(b.document_id,b.client_id,b.file_id)
            JOIN clients c ON c.id=d.client_id AND c.deleted_at IS NULL
            WHERE b.practice_id=$1 AND b.withdrawn_at IS NULL AND {ACTIVE} ORDER BY d.id""",
        practice_id,
    )
    return [dict(r) for r in rows]


async def link_personal_document(
    conn, practice_id: int, client_id: int, document_id: int, actor: str
) -> None:
    async with conn.transaction():
        doc = await conn.fetchrow(
            f"""SELECT d.file_id FROM documents d JOIN clients c ON c.id=d.client_id
                WHERE d.id=$1 AND d.client_id=$2 AND c.deleted_at IS NULL
                AND NULLIF(d.file_id,'') IS NOT NULL AND {ACTIVE} FOR SHARE OF d,c""",
            document_id,
            client_id,
        )
        if not doc:
            raise HTTPException(
                status_code=409, detail="Active personal immigration document required"
            )
        await conn.execute(
            """INSERT INTO practice_beneficiary_documents(practice_id,document_id,client_id,file_id,reviewed_by)
               VALUES($1,$2,$3,$4,$5) ON CONFLICT (practice_id,document_id) DO NOTHING""",
            practice_id,
            document_id,
            client_id,
            doc["file_id"],
            actor,
        )
        # A retry is a no-op only for the exact reviewed owner and original file.
        if not await conn.fetchval(
            """SELECT EXISTS(SELECT 1 FROM practice_beneficiary_documents
                   WHERE practice_id=$1 AND document_id=$2 AND client_id=$3 AND file_id=$4 AND withdrawn_at IS NULL)""",
            practice_id,
            document_id,
            client_id,
            doc["file_id"],
        ):
            raise HTTPException(
                status_code=409, detail="Previous link was withdrawn or its document changed"
            )


async def withdraw_link(conn, practice_id: int, document_id: int, actor: str) -> None:
    # Retain the review record. An old POST retry cannot restore a withdrawn link.
    await conn.execute(
        """UPDATE practice_beneficiary_documents SET withdrawn_at=NOW(), withdrawn_by=$3
           WHERE practice_id=$1 AND document_id=$2 AND withdrawn_at IS NULL""",
        practice_id,
        document_id,
        actor,
    )
