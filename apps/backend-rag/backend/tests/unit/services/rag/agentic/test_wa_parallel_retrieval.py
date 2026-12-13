"""Check overlap without a wall-clock performance threshold."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from backend.services.rag.agentic.wa_package_builder import build_context_package

QUERY = "What documents do I need for a KITAS work permit?"


@pytest.mark.asyncio
async def test_the_two_searches_overlap_and_arrival_order_cannot_change_the_wire():
    async def run(slow: str):
        started = set()
        both = asyncio.Event()
        fast_returned = asyncio.Event()

        async def search(*, collection_override, **kwargs):
            assert kwargs["fallback_to_plain"] is False
            started.add(collection_override)
            if len(started) == 2:
                both.set()
            await both.wait()
            if collection_override == slow:
                await fast_returned.wait()
            else:
                fast_returned.set()
            return {"results": [{"text": collection_override, "score": 0.8}]}

        retriever = Mock(hybrid_search=AsyncMock(side_effect=search))
        async with asyncio.timeout(3):
            package = await build_context_package(
                query=QUERY, history=[], thread_epoch=1, retriever=retriever, dlp=True
            )
        assert started == {"visa_oracle", "legal_unified_hybrid"}
        assert retriever.hybrid_search.await_count == 2
        assert [hit["collection"] for hit in package.chunks] == [
            "legal_unified_hybrid",
            "visa_oracle",
        ]
        return package.wire_text(), package.package_hash

    assert await run("visa_oracle") == await run("legal_unified_hybrid")


@pytest.mark.asyncio
async def test_cancelling_the_build_leaves_no_search_running():
    running = set()
    both = asyncio.Event()

    async def search(*, collection_override, **kwargs):
        running.add(collection_override)
        if len(running) == 2:
            both.set()
        try:
            await asyncio.Event().wait()
        finally:
            running.remove(collection_override)

    async with asyncio.timeout(3):
        build = asyncio.create_task(
            build_context_package(
                query=QUERY,
                history=[],
                thread_epoch=1,
                retriever=Mock(hybrid_search=AsyncMock(side_effect=search)),
            )
        )
        try:
            await both.wait()
        finally:
            build.cancel()
            with pytest.raises(asyncio.CancelledError):
                await build
    assert not running


@pytest.mark.asyncio
async def test_one_failed_collection_keeps_the_other_and_curated_evidence():
    async def search(*, collection_override, **kwargs):
        if collection_override == "visa_oracle":
            raise TimeoutError
        return {"results": [{"text": "evidence", "score": 0.8}]}

    package = await build_context_package(
        query=QUERY,
        history=[],
        thread_epoch=1,
        retriever=Mock(hybrid_search=AsyncMock(side_effect=search)),
        curated_qa_block="curated evidence",
    )
    assert [hit["collection"] for hit in package.chunks] == ["curated_qa", "legal_unified_hybrid"]
