"""The tax card and the NIB attached in "Add company" are read on the Pro.

The values go back to the form and nowhere else: the number is the company's, and the same number
on a client and on a company is a data error for the intake matcher. Invented values only.
"""

from __future__ import annotations

import base64
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers import crm_clients_documents as docs
from backend.services.passport_scan.pro_client import ProOcrUnavailable, ProOcrUnreadable

R = "backend.app.routers.crm_clients_documents"
PAPER = b"synthetic paper"
NPWP = {
    "npwp_number": "00.000.000.1-234.000",
    "printed_name": "PT. SYNTHETIC",
}
NIB = {"nib_number": "0000000001234", "printed_name": "PT SYNTHETIC"}


async def _extract(kind: str, pool: Any, reading: Any, file: str | None = None, access: Any = None):
    body = base64.b64encode(PAPER).decode() if file is None else file
    request = {"npwp": docs.NpwpExtractRequest, "nib": docs.NibExtractRequest}[kind](
        client_id=1, file=body, file_name="paper.pdf"
    )
    reader = AsyncMock(
        **{"side_effect" if isinstance(reading, Exception) else "return_value": reading}
    )
    with (
        patch(f"{R}.verify_client_access", new=access or AsyncMock()),
        patch(f"{R}.read_document", new=reader),
    ):
        handler = {"npwp": docs.extract_npwp, "nib": docs.extract_nib}[kind]
        return await handler(request=request, current_user={"email": "x"}, db_pool=pool), reader


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", ["", "data:image/png;base64,"])
async def test_the_values_go_back_to_the_form_and_to_no_card(prefix: str, mock_db_pool) -> None:
    file = prefix + base64.b64encode(PAPER).decode()
    npwp, reader = await _extract("npwp", mock_db_pool, dict(NPWP), file)
    assert (npwp.success, npwp.npwp) == (True, "000000001234000")
    assert reader.await_args.args[:2] == ("npwp", PAPER)
    nib, reader = await _extract("nib", mock_db_pool, dict(NIB), file)
    assert (nib.success, nib.nib, nib.company_name) == (True, "0000000001234", "PT SYNTHETIC")
    assert reader.await_args.args[:2] == ("nib", PAPER)
    mock_db_pool._mock_conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_name_the_readings_did_not_agree_on_is_left_to_the_person(mock_db_pool) -> None:
    nib, _ = await _extract("nib", mock_db_pool, {**NIB, "printed_name": None})
    assert (nib.success, nib.nib, nib.company_name) == (True, "0000000001234", None)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["npwp", "nib"])
@pytest.mark.parametrize(
    ("failure", "words"),
    [
        (ProOcrUnreadable("x"), "could not be read"),
        (ProOcrUnavailable("x"), "unavailable right now"),
    ],
)
async def test_a_paper_not_read_says_why(
    kind: str, failure: Exception, words: str, mock_db_pool
) -> None:
    result, _ = await _extract(kind, mock_db_pool, failure)
    assert result.success is False and words in result.message


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["npwp", "nib"])
async def test_a_file_that_is_not_base64_is_not_sent(kind: str, mock_db_pool) -> None:
    result, reader = await _extract(kind, mock_db_pool, {}, "invalid!!!")
    assert result.success is False and "base64" in result.message
    reader.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["npwp", "nib"])
async def test_nothing_is_read_for_someone_without_access(kind: str, mock_db_pool) -> None:
    denied = AsyncMock(side_effect=HTTPException(status_code=403))
    reader = MagicMock()
    with pytest.raises(HTTPException), patch(f"{R}.base64.b64decode", new=reader):
        await _extract(kind, mock_db_pool, {}, "eA==", denied)
    reader.assert_not_called()
